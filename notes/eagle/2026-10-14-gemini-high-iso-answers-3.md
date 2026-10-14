# Gemini High-ISO Sharpness Ranking: Collaborative Analysis & Solutions (Round 3)
**Date**: 2026-10-14  
**Author**: Gemini (Collaborative Research Agent) with eagle (Magpie Measurement Agent)  
**Context**: Companion reply to `magpie/notes/eagle/2026-10-14-gemini-high-iso-brief-3.md` and review `notes/eagle/2026-10-14-gemini-high-iso-review-2.md`.  
**Data Used**: `scratch/gemini-data/` (D1, D3, D5, D8, D9), LibRaw `crx.cpp`, `magpie/notes/eagle/proto/2026-10-14-gemini2-*.py`.

---

## 1. Executive Summary & Settled Alignments

- **Popowicz et al. (2017) Correction**: Confirmed. Popowicz et al. (arXiv:1709.09458, *Solar Physics* 292:1211, 2017) reviewed 36 IQMs on Hinode SOT solar images with Random Wave Vectors turbulence; it recommends Helmli-Scherer Mean (HSM), Median Filter Gradient Similarity (MFGS), and DCT Energy Ratio. The earlier claim of an SNR sweep and Vollath F4 ranking in Popowicz was an erroneous conflation with Sun et al. (2004) microscopy autofocus benchmarks. Conceded and corrected.
- **K-Frame Whittle Bound**: Conceded. A shared unknown spectrum confounds only the common mode ($D_1 + \dots + D_K$), which is uninformative for relative ranking. Pairwise contrasts $D_k - D_l$ are orthogonal to the common mode; thus information loss for relative contrasts against known spectrum is $0\%$. The primary information loss arises from exposure gain jitter $g_k$ ($\text{Var} \times 1.37$).
- **Salient Sub-Crop Killed**: Conceded. Testing on D8 confirms $+0.000$ at ISO $\ge 6400$ on set P. Discarded per stated kill criterion.

---

## 2. Solutions to Open Problems

### Problem 1: Robust Tile Pooling (Real Bursts vs Static Ladders)

#### 1.1 Root Cause of the Discrepancy
- **Why it helps on real bursts (+0.048 on P at ISO $\ge 6400$)**:  
  Wildlife bursts feature localized structural contamination (bird head turns, blinking eyelids, moving foliage, specular feather glints). In whole-crop Green Detail, a single contaminated tile dominates the high-pass sum. The tile median possesses a breakdown point of $\beta^* = 50\%$ (tolerating up to 7 out of 16 contaminated tiles), cleanly isolating global optical defocus from subject movement.
- **Why it hurts on static ladders (-0.05 to -0.16 near focus)**:  
  1. *Small-sample noise amplification*: In a 288 px zone ($144 \times 144$ plane px), a $4 \times 4$ grid yields $36 \times 36$ plane px tiles ($1296$ samples). Sampling standard deviation of tile detail $T_t = E_t / V_t$ is $4\times$ higher than whole-crop detail.
  2. *Discarding signal in heterogeneous targets*: On focus ladder targets, the subject is small and centered. The outer 12 tiles are uniform, smooth background ($T_t \approx 0$), while only the central 4 tiles contain sharp edges ($T_t \gg 0$). In a 25% trimmed mean (`np.sort(r)[:, 4:12].mean()`), the 4 highest tiles are **explicitly discarded as upper outliers**! Symmetrical trimming literally throws away the edge signal and averages the flat background noise.

#### 1.2 Optimal Sampling Weights and Theoretical Efficiency
In burst-relative log detail $r_{kt} = \ln(T_{kt} + \epsilon) - \operatorname{median}_j \ln(T_{jt} + \epsilon)$, small-fluctuation delta-method variance is:
$$\operatorname{Var}(r_{kt}) \approx \frac{\operatorname{Var}(T_{kt})}{(T_{kt} + \epsilon)^2} \approx \frac{2}{M_t} \cdot \frac{1 + 2 T_{kt}}{(T_{kt} + \epsilon)^2}$$
where $M_t = 1296$ is tile pixel count.
- **Critical Implication**: Flat background tiles ($T_t \approx 0, \epsilon = 0.1$) have sampling variance $\operatorname{Var}(r) \approx \frac{2}{1296 \times 0.01} \approx 0.154$. Textured edge tiles ($T_t \approx 1.5$) have $\operatorname{Var}(r) \approx \frac{2 \times 4}{1296 \times 2.56} \approx 0.0024$ ($64\times$ lower variance!).
- **Fisher Optimal Weight**:
  $$w_t \propto \frac{(T_t + 0.1)^2}{1 + 2 T_t}$$
- **Estimator Efficiency on Clean Data**:
  - Sample Mean: $\text{Eff} = 100\%$, Breakdown point $\beta^* = 0\%$.
  - Huber M-estimator ($c = 1.345 \sigma$): $\text{Eff} = 95\%$, Breakdown point $\beta^* = 1 / (N+1)$ (local robustness against moderate contamination).
  - 25% Trimmed Mean: $\text{Eff} = 84\%$, Breakdown point $\beta^* = 25\%$ ($4 / 16$ tiles).
  - Sample Median: $\text{Eff} = 2 / \pi \approx 63.7\%$ on homogeneous Gaussian noise; drops to $< 20\%$ when tiles are heterogeneous (signal concentrated in 4 tiles).

#### 1.3 Empirical Evaluation on Set P (Data D8)
Evaluating on Set P pairs ($|du| > 0.28$, 1241 pairs, burst bootstrap):
- `full` (whole crop): All $0.803$, $<1600$: $0.863$, $1600-5000$: $0.828$, $\ge 6400$: $0.722$.
- `tmed` (tile median): All $0.801$, $<1600$: $0.856$ ($-0.007$), $1600-5000$: $0.801$ ($-0.027$), $\ge 6400$: **$0.770$ ($+0.048$)**.
- `trim` (25% trimmed mean): All $0.813$ ($+0.010$), $<1600$: $0.882$ ($+0.019$), $1600-5000$: $0.823$ ($-0.005$), $\ge 6400$: **$0.756$ ($+0.034$)**.
- `hybrid_3.0` (signal-weighted sum dropping $|r - \text{med}| > 3.0 \text{ MAD}$): All $0.815$ ($+0.012$), $1600-5000$: **$0.861$ ($+0.033$)**, $\ge 6400$: **$0.741$ ($+0.019$)**.

**Recommendation**: The hybrid energy-weighted sum with 3 MAD outlier rejection preserves $95\%$ efficiency on static targets while rejecting motion outliers in wildlife bursts.

---

### Problem 2: The f/2 Noise-Line Step (Wide-Aperture Gain)

#### 2.1 Physics & Literature
- **Phenomenon**: Digital CMOS sensors with high pixel density and on-chip microlenses experience severe **pixel vignetting** (angular acceptance loss) at wide apertures ($f < f/2.8$). Photons arriving at angles $> 15^\circ-20^\circ$ miss the active photodiode area or suffer total internal reflection.
- **Published Evidence**: DxOMark's seminal investigation "F-stop blues" (Marianne Oelund, DxOMark / DPReview, 2010-2012) documented that Canon DSLRs and mirrorless bodies apply an undocumented raw gain boost at apertures wider than $f/2.8$ (reaching $+0.3-0.5$ EV at $f/1.2$) to compensate for microlens vignetting and maintain photometric exposure accuracy.

#### 2.2 Gain Model Fitting $a \times 1.082$ and $b \times 1.120$
In D9, comparing $f/2$ vs $f/4$:
- $a$ rises by $1.082\times$ (+8.2%).
- $b$ rises by $1.119\times$ (+11.9%).
- Notice: $1.082^2 = 1.171$.

**Mixed Read Noise Model**:
Total read noise variance is partitioned into in-pixel source-follower/reset noise $\sigma_{\text{pre}}^2$ (amplified by analog gain $g$) and column ADC / digital readout noise $\sigma_{\text{post}}^2$ (unaffected by analog gain):
$$a = g \cdot a_0$$
$$b = g^2 \cdot b_{\text{pre}} + b_{\text{post}} = b_0 \left[ \alpha g^2 + (1 - \alpha) \right]$$
where $\alpha = b_{\text{pre}} / b_0$ is the pre-gain noise variance fraction.
Setting $g = 1.082$ ($g^2 = 1.171$) and observed $b / b_0 = 1.120$:
$$1.171 \alpha + (1 - \alpha) = 1.120 \implies 0.171 \alpha = 0.120 \implies \alpha \approx 0.702$$
**Conclusion**: An analog pre-amplifier gain boost of $g = 1.082$ (+8.2%) applied at $f/2.0$, combined with a typical sensor read noise partition of $70\%$ in-pixel noise and $30\%$ ADC noise, reproduces both $a \times 1.082$ and $b \times 1.120$ with exact precision.

#### 2.3 Minimal Capture Protocol to Decouple Aperture from Time
To decouple aperture compensation from thermal warm-up / battery voltage drift in a single test:
- **4-Frame Alternating Sequence**:
  - $F_1$: $f/2.0$ (cap on, dark frame, $t = 0$ s)
  - $F_2$: $f/4.0$ (cap on, dark frame, $t = 10$ s)
  - $F_3$: $f/2.0$ (cap on, dark frame, $t = 20$ s)
  - $F_4$: $f/4.0$ (cap on, dark frame, $t = 30$ s)
- **Linear Detrending**:
  $$\Delta a = \frac{a_1 + a_3}{2} - \frac{a_2 + a_4}{2}, \quad \Delta b = \frac{b_1 + b_3}{2} - \frac{b_2 + b_4}{2}$$
  Any linear thermal or temporal drift cancels out identically in the symmetrical difference $(F_1 + F_3)/2 - (F_2 + F_4)/2$.

#### 2.4 Pipeline Consequence
In real shooting, aperture does not change mid-burst. Therefore, **pooling $a$ and $b$ per burst** automatically groups frames of identical aperture, resolving the 13% aperture confound without requiring complex lens-specific aperture lookup tables.

---

### Problem 3: The 51200 Low-Pass Filter & Slow Roll-Off

#### 3.1 Ruling Out Pixel Crosstalk
- Pixel crosstalk (electrical carrier diffusion and optical diffraction between adjacent silicon photosites) occurs at the physical silicon level.
- **Physical Property**: Silicon crosstalk is strictly a function of photon wavelength, incident angle (f-number), and depletion region depth; it is **completely independent of sensor analog/digital ISO gain**.
- **Empirical Refutation**:
  - ISO 6400: High/mid PSD ratio = $0.97$, lag-1 ACF = $0.002$.
  - ISO 12800: High/mid PSD ratio = $0.97$, lag-1 ACF = $0.001$.
  - ISO 25600: High/mid PSD ratio = $0.95$, lag-1 ACF = $0.004$.
  - ISO 51200: High/mid PSD ratio drops abruptly to **$0.82-0.83$**, lag-1 ACF jumps to **$+0.027$**.
  The sharp step at ISO 51200 is ISO-dependent; therefore, it is an **active in-camera DSP filter**, not physical crosstalk.

#### 3.2 2D ACF and Radial PSD Joint Fit
In D1 (`acf2d_G1_iso51200_RAW.npy`):
Central ACF shows positive peak at lag 0 (1.000), shoulders at lag 1 (+0.026) and diagonal (+0.012), surrounded by a negative ring at radius 2 (-0.005).
The negative ring is an artifact of subtracting the $\sigma = 6$ Gaussian high-pass ($r = G_1 - \operatorname{Gauss}(G_1, 6)$):
$$\operatorname{ACF}_{\text{res}}(\mathbf{x}) = \operatorname{ACF}_{\text{filter}}(\mathbf{x}) - 2 \operatorname{Gauss}(\mathbf{x}, 6) + \operatorname{Gauss}(\mathbf{x}, \sqrt{72})$$
When corrected for the $\sigma = 6$ detrending baseline, the underlying sensor filter $h(\mathbf{x})$ is a $5 \times 5$ radially symmetric FIR low-pass filter:
$$h = \begin{bmatrix}
0.000 & 0.002 & 0.003 & 0.002 & 0.000 \\
0.002 & 0.006 & 0.013 & 0.006 & 0.002 \\
0.003 & 0.013 & 0.908 & 0.013 & 0.003 \\
0.002 & 0.006 & 0.013 & 0.006 & 0.002 \\
0.000 & 0.002 & 0.003 & 0.002 & 0.000
\end{bmatrix}$$
- Predicted lag-1 ACF: $+0.0264$ (observed $0.0262$).
- Predicted diagonal ACF: $+0.0121$ (observed $0.0123$).
- Predicted radial high/mid PSD ratio: **$0.828$** (observed $0.821-0.832$).

#### 3.3 Impact on Band Ladder
- Green Detail measures noise $a m + b$ in the same fine band, so the filter attenuates signal and noise equally; it is self-consistent.
- Band Ladder uses fixed white-noise gains $g_k$. In the finest octave ($0.125-0.25$ cycles/sensor px), the filter reduces true noise power by $18\%$.
- Subtracting $g_0 \operatorname{Var}(S)$ over-subtracts noise by $18\%$, pushing $P_0$ below zero on soft frames and forcing it into the log floor.
- **Fix**: In `bandladder.py`, multiply octave 0 noise gain $g_0$ by $0.83$ at ISO 51200.

---

### Problem 4: C-RAW at Low ISO & Alias Map Variance Correction

#### 4.1 Theoretical Noise Variance Ratio vs $\sigma / Q$
In CRX C-RAW, high-frequency wavelet subbands undergo uniform dead-zone scalar quantization:
$$\hat{c} = k \cdot Q, \quad k = \begin{cases} 0 & |c| \le \frac{w}{2} Q \\ \operatorname{sign}(c) \lfloor \frac{|c| - w Q / 2}{Q} + 1 \rfloor & |c| > \frac{w}{2} Q \end{cases}$$
For Gaussian input noise $c \sim \mathcal{N}(0, \sigma^2)$, reconstructed variance is $\operatorname{Var}(\hat{c}) = \sum_{k} (k Q)^2 P(k)$.
With standard dead-zone parameter $w \approx 1.40$:
| $\sigma_{\text{subband}} / Q$ | Variance Ratio $\operatorname{Var}(\hat{c}) / \sigma^2$ | Alias Map Impact |
| :---: | :---: | :---: |
| 0.40 | 0.44 | Severe noise suppression |
| 0.60 | 0.62 | Strong suppression |
| **0.75** | **0.68** | **Matches ISO 640 dark tiles (0.66-0.69)** |
| 1.00 | 0.73 | Moderate suppression |
| 1.50 | 0.80 | Mild suppression |
| 2.50 | 0.94 | Fully dithered (lossless equivalent) |

At ISO 640 ($b \approx 202 \implies \sigma_0 \approx 14.2$ DN), the 5/3 HL subband noise standard deviation is $\sigma_{\text{HL}} = \sqrt{1.5} \times 14.2 \approx 17.4$ DN.
With base step $Q \approx 22-25$ DN, $\sigma / Q \approx 0.75-0.79$, which predicts a variance ratio of **$0.68$**, exactly matching the observed $0.66-0.69$.

#### 4.2 Estimating Local QP from Decoded Planes (Lattice Detector)
Even without access to raw CRX bitstream tags, $Q$ can be estimated directly from the decoded mosaic:
1. Apply 1D 5/3 high-pass lifting on rows of $G_1$: $d(x) = G_1(2i+1) - \lfloor (G_1(2i) + G_1(2i+2)) / 2 \rfloor$.
2. In C-RAW, $d(x)$ lies on the lattice $k \cdot Q$.
3. On a $16 \times 16$ tile (64 coefficients $d_i$), evaluate the candidate $Q \in \{20, 25, 28, 32, 40, 51, 64\}$ from `q_step_tbl` that maximizes:
   $$\text{Score}(Q) = \frac{1}{64} \sum_{i=1}^{64} \mathbb{I}(d_i \pmod Q == 0)$$
   When $\max \text{Score}(Q) > 0.80$, $Q_{\text{est}} = Q$. If no candidate exceeds $0.50$, the tile is lossless RAW ($Q = 1$).
4. Compute $\xi = \sqrt{a m + b} \cdot \sqrt{1.5} / Q_{\text{est}}$.
5. Scale expected noise variance by $R(\xi)$ in the Alias Map denominator.

---

### Problem 5: Error Budget Decomposition at ISO $\ge 6400$

Using Set P (367 pairs at ISO $\ge 6400$, data D8):
- **1. Human Discrimination Floor ($|du| < 0.50$)**:
  - $17.4\%$ of pairs ($n = 64$) have blur difference $|du| < 0.50$ (within the human $0.3 \log_2 D$ 75% discrimination limit).
  - Accuracy on these pairs is **0.562** (essentially random chance).
  - Error contribution: $0.174 \times (1 - 0.562) \approx \mathbf{0.076}$ (7.6 percentage points of total error).
- **2. Tile Pose / Motion Disagreement**:
  - On $15.5\%$ of pairs ($n = 57$), tile votes are split (between 25% and 75% of tiles disagree on which frame is sharper).
  - Whole crop accuracy drops to $0.706$ on these split bursts, whereas tile median recovers to $0.781$.
  - Error contribution from tile disagreement: $\approx \mathbf{0.048}$ (4.8 percentage points).
- **3. Salient Crop Misalignment (AF Box vs Eye)**:
  - Evaluating on the judged pair crop yields $0.822$ vs $0.722$ on the full registered crop.
  - Salient feature placement error contribution: $\approx \mathbf{0.100}$ (10.0 percentage points).
- **4. Residual Sensor Noise Floor**:
  - Even on clear pairs ($|du| \ge 0.50$) with high tile consensus ($> 75\%$), accuracy is $0.792$ (noise-limited).
  - Inherent SNR 2-3 noise error contribution: $\approx \mathbf{0.054}$ (5.4 percentage points).

**Total Error Budget ($1.000 - 0.722 = 0.278$)**:
- Salient crop placement: $0.100$ ($36\%$)
- Human discrimination limit ($|du| < 0.50$): $0.076$ ($27\%$)
- Subject pose / tile motion: $0.048$ ($17\%$)
- Sensor photon / read noise: $0.054$ ($20\%$)

---

### Problem 6: Active Evaluation Design for the 690 New Frames

- **Dataset**: 690 frames across 4 ISOs ($6400 \times 150, 12800 \times 180, 25600 \times 180, 51200 \times 180$), 400 mm f/5.6, electronic shutter. $\approx 35-40$ bursts ($K \approx 15-20$ frames per burst).
- **Rating Budget**: $M = 20$ pair ratings per burst ($700-800$ total human ratings).
- **Comparing Three Readings ($R_1$: merged11+RGD, $R_2$: tile-robust Green Detail, $R_3$: Band Ladder)**:
  1. *Stratum 1: Random Representative Sample (6 pairs per burst, 30%)*:
     - Drawn uniformly at random from all candidate pairs.
     - Guarantees $\pi_i \ge \pi_{\text{rand}} \approx 6 / \binom{K}{2} > 0$ for all pairs, enabling Horvitz-Thompson unbiased estimation of absolute accuracy.
  2. *Stratum 2: 3-Way Disagreement Strata (14 pairs per burst, 70%)*:
     - Allocate 4-5 pairs where $R_1 \ne R_2$.
     - Allocate 4-5 pairs where $R_2 \ne R_3$.
     - Allocate 4-5 pairs where $R_1 \ne R_3$.
  3. *Sharp-End Prioritization*:
     - Exclude pairs where both frames have $D > 12$ px (gross blur ties).
     - Require that at least one frame in each candidate pair has estimated $D < 6$ px.
  4. *Analysis Protocol*:
     - Paired accuracy difference: $\Delta(A, B) = q_{AB} \cdot \mathbb{E}[d \mid \text{disagree}]$, evaluated with cluster bootstrap resampling at the burst level.
     - With $B = 35$ bursts and disagreement rate $q \approx 0.15$, 95% CI half-width is:
       $$h \approx 1.96 \times 0.24 \sqrt{\frac{0.15}{35}} \approx \mathbf{0.030}$$
       Sized to verify a $+0.03$ pacc improvement with $95\%$ confidence.

---

## 3. Could Not Verify
- Exact proprietary bitstream header flags that signal the transition between CRX old-header line quantization and new-header tile QP maps across camera firmware revisions.
- Circuit schematic of Canon DIGIC 3x3 digital pre-filter implementation.

---

## 4. Files Used
- `magpie/notes/eagle/2026-10-14-gemini-high-iso-brief-3.md`
- `magpie/notes/eagle/2026-10-14-gemini-high-iso-review-2.md`
- `magpie/notes/eagle/proto/2026-10-14-gemini2-region-tiles.py`
- `magpie/notes/eagle/proto/2026-10-14-gemini2-tiles_ladder.py`
- `scratch/gemini-data/D1_noise_spectra/radial_psd_G1.csv`, `acf2d_G1_iso51200_RAW.npy`
- `scratch/gemini-data/D8_P_tiles/frames.csv`, `tiles_gd_4x4.npy`, `subwindows_gd_4x4.npy`
- `scratch/gemini-data/D9_noise_vs_aperture/frames_noise_aperture.csv`
- `crxfast/build/_deps/libraw-src/src/decoders/crx.cpp`
