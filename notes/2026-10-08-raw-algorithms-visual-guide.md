# Visual Guide to the RAW Algorithm Family in Magpie

This visual guide documents the full taxonomy of RAW sensor-domain algorithms developed for Canon CR3 processing in the Magpie pipeline. Each section explains the physical principles, sensor-coordinate mathematics, detection mechanisms, and implementation architectures, accompanied by diagnostic visualizations generated from Canon EOS R5 Mark II frames.

---

## Complete Taxonomy of RAW Algorithms

```
                          RAW Sensor Pipeline & Algorithm Family
                                            │
    ┌───────────────────────────────────────┼───────────────────────────────────────┐
    │                                       │                                       │
1. RAW Detail & Detection               2. Noise & Calibration                  3. Image Processing & Optics
    ├─ Spike S2 (Edge Gated Cross)          ├─ Frame Noise Estimator (Slope a)      ├─ Bayer Denoiser (Adaptive CFA)
    ├─ v1 Ungated Cross Spectrum            ├─ Optical Black / Dark Strip (b, blk)  ├─ Diffraction Correction (Δr2)
    └─ Spike S1 (Split-Green Steepness)     └─ Noise Gate & Noise Anchor (srel)     └─ RAW Luma Crop & Tone Recon
```

---

## 1. RAW Detail & Edge Detection

### 1.1 Spike S2: Edge Gated Cross (Production Architecture)

**Location**: `sharplib/src/rawcross.cpp`, `rawcross_scalar.cpp`, `rawcross_avx2.cpp`, `rawcross_avx512.cpp`, `field/rawgate.py`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/s2_edge_gated_cross.png`

![Spike S2: Edge Gated Cross](/home/yaro/magpie-data/_scratch/raw_algo_visuals/s2_edge_gated_cross.png)

#### Mechanism & Math
Spike S2 measures high-frequency cross-spectral energy between the Green plane $G = (G_1 + G_2)/2$ and the chromatic sum plane $D = (R + B)/2$. Because Green and chromatic pixels occupy disjoint sensor sites, their photon shot noise and read noise are uncorrelated across planes:
$$\mathbb{E}[N_G(x, y) \cdot N_{RB}(x, y)] = 0$$

In the frequency domain, 2D PocketFFT transforms $G$ and $D$ on the half-resolution grid. An aperture-limited frequency diamond ($|f_x| + |f_y| \le 0.5\text{ cyc/px}$) isolates optical signal from diagonal quincunx replica aliases. Within this diamond, brickwall bandpass filters isolate:
- **Reference Band (REF)**: $0.05 \le f \le 0.10\text{ cyc/px}$
- **High-Frequency Detail Band (B2)**: $0.15 \le f \le 0.25\text{ cyc/px}$

Spatial inverse transforms yield bandpass fields $g_{B2}(y, x)$ and $rb_{B2}(y, x)$. Their pointwise product forms the spatial cross-energy density:
$$P_{B2}(y, x) = g_{B2}(y, x) \cdot rb_{B2}(y, x)$$

#### Spatial Mask Gating
To eliminate bokeh noise dilution, edge detection runs on $(R+B)/2$ using a 1D separable Gaussian derivative filter:
$$g(x) = \frac{1}{\sqrt{2\pi}} e^{-x^2 / 2}, \quad g'(x) = -x \cdot g(x)$$
$$\nabla D = (g'_x * g_y * D, \; g_x * g'_y * D)$$
Pixel-level noise variance follows the calibrated sensor model:
$$\sigma_{\text{filt}}^2(y, x) = \|g\|^2 \|g'\|^2 \left( \frac{a}{2} \max(D, 0) + \frac{b_R + b_B}{4} \right)$$
$$z(y, x) = \frac{|\nabla D(y, x)|}{\sigma_{\text{filt}}(y, x)}$$
Pixels with $z \ge 5.0$ are dilated with radius $r=3$ half-res pixels (6 sensor pixels) to form binary mask $M(y, x)$. Cross-energy is accumulated exclusively over $M$:
$$S_{B2} = \sum_{(y, x) \in M} P_{B2}(y, x), \quad \gamma = \frac{\sum_{(y, x) \in M} w^4(y, x)}{\sum_{\text{window}} w^4(y, x)}$$

---

### 1.2 v1 Ungated Cross Spectrum (Baseline Model)

**Location**: `sharplib/src/rawfeat.cpp`, `sharplib/src/rawfeat_impl.inl`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/v1_ungated_cross.png`

![v1 Ungated Cross Spectrum](/home/yaro/magpie-data/_scratch/raw_algo_visuals/v1_ungated_cross.png)

#### Mechanism & Area Dilution Defect
The v1 algorithm computes cross-spectral power identically in the frequency domain, but integrates over the entire AF box window ($M(y, x) = 1$ everywhere).
While the expected noise product is zero ($\mathbb{E}[N_G \cdot N_{RB}] = 0$), the variance of the cross-energy estimator scales with the total area $A_{\text{window}}$:
$$\text{Var}(S_{B2}) \propto \int_{\text{window}} \sigma_G^2(y, x) \sigma_{RB}^2(y, x) \, dy \, dx \propto A_{\text{window}}$$

In frames containing out-of-focus background, bokeh, or flat surfaces, the signal is confined to a tiny edge feature ($\gamma \ll 0.10$), while noise variance accumulates across 100% of the window. This area dilution depresses the measured cross-correlation $r^2$ toward zero, leading to false-soft misclassifications on crisp edges embedded in shallow depth of field.

---

### 1.3 Spike S1: Split-Green Steepness (Quincunx Phase Shift)

**Location**: `sharplib/src/rawsteep.cpp`, `sharplib/include/sharp/rawsteep.h`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/s1_split_green_steepness.png`

![Spike S1: Split-Green Steepness](/home/yaro/magpie-data/_scratch/raw_algo_visuals/s1_split_green_steepness.png)

#### Mechanism & High-ISO Collapse Analysis
Spike S1 exploits the two interleaved quincunx green subgrids $G_1$ and $G_2$. $G_2$ is subpixel-displaced from $G_1$ by $(\Delta r, \Delta c) = (0.5, -0.5)$ half-res pixels. S1 aligns them via Fourier phase shift:
$$G_{2s}(\mathbf{k}) = G_2(\mathbf{k}) \cdot e^{2\pi i (k_y \Delta r + k_x \Delta c)}$$
Gradients are evaluated at fine scale $s_f = 0.7$ and coarse scale $s_c = 2.0$ px. The local cross-gradient product is:
$$Q_k = \nabla G_1 \cdot \nabla G_{2s} = \partial_x G_1 \partial_x G_{2s} + \partial_y G_1 \partial_y G_{2s}$$
The steepness ratio is defined as:
$$\rho^2 = \frac{\langle Q_f \rangle}{\langle Q_c \rangle}, \quad \sigma_{\text{eq}} = 2 \sqrt{\frac{s_c^2 - \rho^2 s_f^2}{\rho^2 - 1}}$$

#### Why S1 Collapsed at ISO $\ge 6400$
Although $\mathbb{E}[Q_k] = |\nabla s|^2$, the estimator variance is quadratic in the sensor noise variance:
$$\text{Var}(Q_k) \approx \frac{\sigma_{\text{noise}}^4}{N_{\text{edge}}}$$
At ISO 6400–12800, $\sigma_{\text{noise}}$ is an order of magnitude larger than at ISO 100. On thin bird plumage and sparse insect whiskers ($N_{\text{edge}} \le 500$), the stochastic variance of $\langle Q_c \rangle$ exceeds its expected value. $\langle Q_c \rangle$ frequently evaluates to negative or near-zero numbers, causing $\rho^2 \le 1.0$ or $\rho^2 < 0$, making $\sigma_{\text{eq}}$ produce $\infty$ or NaNs. S1 was superseded by S2.

---

## 2. RAW Noise & Calibration

### 2.1 Frame Noise Estimator & Optical Black

**Location**: `field/framenoise.py`, `sharplib/src/framenoise_impl.inl`, `field/rawfeat.py`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/frame_noise_optical_black.png`

![Frame Noise & Optical Black](/home/yaro/magpie-data/_scratch/raw_algo_visuals/frame_noise_optical_black.png)

#### Zero-Table Sensor Read Architecture
Unlike conventional raw pipelines relying on hardcoded camera profile tables, Magpie measures noise physics directly from each individual frame:
1. **Dark Strip (Optical Black)**: Columns 8 to 248 on the sensor left margin are physically masked from light. The mean of these pixels establishes the true sensor black level $\text{blk}$, and their column-mean-subtracted variance measures per-channel read noise $b_R, b_{G1}, b_{G2}, b_B$.
2. **640-Row Band Read**: A 640-row stripe encompassing the AF box and margin is read in a single contiguous memory stream.
3. **64-px Exclusion Zone**: A 64-pixel guard band surrounding the AF box is strictly excluded from noise fitting to prevent edge detail from corrupting the photon shot noise measurement.
4. **Quincunx Residual Regression**: In illuminated regions, Green residual $e_G = (G_1 - G_2)/\sqrt{2}$ eliminates local scene content. Tiling the band into $16 \times 16$ blocks yields variance versus mean pairs $(m_k, \text{Var}_k)$. Linear regression yields:
$$\text{Var}(m) = a \cdot m + b$$
The slope $a$ (in $\text{DN}/e^-$) represents the physical system gain without any EXIF tables.

---

### 2.2 Noise Gate & Noise Anchor

**Location**: `field/rawgate.py`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/noise_gate_anchor.png`

![Noise Gate & Noise Anchor](/home/yaro/magpie-data/_scratch/raw_algo_visuals/noise_gate_anchor.png)

#### Equal-$s_{\text{rel}}$ Noise Transfer
Decoding RAW pixels incurs an 80 ms latency. In clean images, embedded JPEG features are already noise-free and achieve optimal AUC. The Noise Gate decides whether to decode RAW based on JPEG noise $\text{fa\_sn}$ against a calibrated threshold $t$:
$$s_{\text{rel}} = \frac{\sqrt{a \cdot m_{\text{ref}} + b}}{m_{\text{ref}}}, \quad m_{\text{ref}} = \frac{\text{white} - \text{black}}{8}$$
Reference curve on R5 Mark II benchmark shoot:
$$\ln \text{fa\_ref} = 0.7738 + 0.7390 \cdot \ln\left(\frac{s_{\text{rel}}}{0.04960}\right)$$
The transfer ratio between a camera setting's JPEG noise and the reference shoot scales the anchor threshold:
$$t = \text{clamp}(2.3 \cdot \text{ratio}, \; 0.4, \; 1.0)$$
RAW features are computed if and only if $\text{fa\_sn} \ge t$.

---

## 3. RAW Image Processing & Optics

### 3.1 Bayer Denoiser (Adaptive CFA Filtering)

**Location**: `field/denoise.py`, `sharplib/src/denoise.cpp`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/bayer_denoiser.png`

![Bayer Denoiser](/home/yaro/magpie-data/_scratch/raw_algo_visuals/bayer_denoiser.png)

#### Noise-Model-Driven CFA Filter
Operates directly on the un-demosaiced Bayer CFA mosaic. Instead of heuristic bilateral spatial filtering, it applies local variance-guided filtering using the exact frame noise slope $a$ and read noise $b$.
Filter weights adapt dynamically to local SNR, smoothing flat photon shot noise while preserving single-pixel sensor transitions.

---

### 3.2 Diffraction Correction on RAW Detail

**Location**: `field/diffraction.py`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/diffraction_raw.png`

![Diffraction Correction](/home/yaro/magpie-data/_scratch/raw_algo_visuals/diffraction_raw.png)

#### Polychromatic Wave Optics Correction
At small apertures ($f/8$ to $f/22$), diffraction spreads the optical point spread function into an Airy disk of diameter $d = 2.44 \cdot \lambda \cdot N$.
The optical transfer function roll-off lowers cross-spectral correlation $r^2$ even when the subject is in perfect focus.
Magpie calculates polychromatic wavelength-weighted optical MTF across Red (650 nm), Green (530 nm), and Blue (470 nm) and applies posterior shift $\Delta r^2$:
$$r^2_{\text{post}} = r^2 - \Delta r^2(N, \text{pitch}, \text{focal})$$
This restores focus ratings depressed by wave-optics diffraction softening.

---

### 3.3 RAW Luma Crop & Dynamic Tone Reconstruction

**Location**: `field/rawcrop.py`  
**Diagnostic Output**: `magpie-data/_scratch/raw_algo_visuals/raw_luma_tone.png`

![RAW Luma Tone Reconstruction](/home/yaro/magpie-data/_scratch/raw_algo_visuals/raw_luma_tone.png)

#### Monotonic Spline Tone Transfer
Sensor linear counts span a 14-bit linear dynamic range ($0$ to $16383$), whereas the embedded JPEG applies complex camera tone curves, picture styles, and contrast curves.
`rawcrop.tone_curve` calculates quantile knot distributions and fits a monotonic piecewise cubic spline mapping linear sensor luminance to perceptual 8-bit grey levels ($0$ to $255$).
This enables direct visual comparison and feature extraction matching the camera's JPEG engine without clipping highlights or crushing shadow details.

---

## Benchmark & Performance Summary

| Algorithm | Domain | Precision | Threads | Latency (Zen 5) | AUC Impact |
|:---|:---|:---|:---|:---|:---|
| **Spike S2 (Edge Gated)** | Spatial + Fourier | Float32 | 1 core | **1.4 ms** | **+0.047 to +0.25** over JPEG |
| **v1 Ungated Cross** | Frequency | Double64 | 1 core | 3.9 ms | Depressed by bokeh dilution |
| **Spike S1 (Split-Green)** | Quincunx Gradients | Double64 | 1 core | 2.1 ms | Collapsed at ISO $\ge 6400$ |
| **Frame Noise Estimator**| Quincunx Residual | Float32 | 1 core | 0.8 ms | Foundation for zero-table model |
| **Optical Black (OB)** | Margin Strip | Float32 | 1 core | 0.1 ms | Hardware-calibrated read noise |
| **Bayer Denoiser** | Spatial CFA | Float32 | Multi | 12.0 ms | Clean 100% crop visualization |
| **Diffraction Correction**| Analytic Wave MTF | Float64 | 1 core | < 0.01 ms | Recovers $f/8-f/22$ soft frames |
| **RAW Luma Reconstruction**| Spline Quantiles | Float32 | 1 core | 4.2 ms | Exact perceptual tone match |
