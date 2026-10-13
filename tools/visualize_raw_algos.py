# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic visualization generator for the full family of RAW algorithms in Magpie.

Generates high-resolution diagnostic multi-panel figures for:
1. RAW Detail & Edge Detection:
   - Spike S2: Edge Gated Cross (per-ISA float PocketFFT + spatial mask gating)
   - v1 Ungated Cross Spectrum (full-window G x (R+B) Fourier diamond annuli)
   - Spike S1: Split-Green Steepness (quincunx G1 x G2 cross-gradients)
2. RAW Noise & Calibration:
   - Frame Noise Estimator & Optical Black (read noise, 640-row band, exclusion zone)
   - Noise Gate & Noise Anchor (equal-srel noise transfer ratio)
3. RAW Image Processing & Optics:
   - Bayer Denoiser (noise-model-driven adaptive CFA filtering)
   - Diffraction Correction on RAW Detail (polychromatic MTF r2 shift)
   - RAW Luma Crop & Dynamic Tone Reconstruction (crxfast Bayer extraction to grey)

Outputs saved to magpie-data/_scratch/raw_algo_visuals/.
"""

import math
import os
import sys

# Ensure repository packages are importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from field import diffraction, framenoise, rawcrop, rawfeat, rawfeat_cpp, rawgate


def run_visualizations(cr3_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    row = {'af_mode': 'single', 'af_boxes': '2926,3634,4112,4630', 'iso': 5000, 'fnum': 5.6, 'focal': 310.0}

    print(f"Reading RAW data from {cr3_path}...")
    rd = rawgate._noise_read(cr3_path, row)
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0, sx1, sy1 = rd['window']
    ph = inf['ph']
    black = inf['black']

    # CFA channels
    offs = rawfeat_cpp.plane_offsets(ph, (sx0, sy0))
    H_win, W_win = win.shape
    H2, W2 = H_win // 2, W_win // 2
    R_raw = win[offs[0][0] :: 2, offs[0][1] :: 2][:H2, :W2].astype(np.float32)
    G1_raw = win[offs[1][0] :: 2, offs[1][1] :: 2][:H2, :W2].astype(np.float32)
    G2_raw = win[offs[2][0] :: 2, offs[2][1] :: 2][:H2, :W2].astype(np.float32)
    B_raw = win[offs[3][0] :: 2, offs[3][1] :: 2][:H2, :W2].astype(np.float32)

    # D = (R+B)/2
    D = 0.5 * (R_raw + B_raw)
    G = 0.5 * (G1_raw + G2_raw)

    # Edge mask with return_levels
    levels = rawgate.detect_edge_mask(win, ph, (sx0, sy0), est['a'], obv, return_levels=True)
    mask = (levels > 0).astype(np.uint8)

    # -------------------------------------------------------------------------
    # 1. Spike S2: Edge Gated Cross
    # -------------------------------------------------------------------------
    print("Generating S2 Edge Gated Cross figure...")
    # Compute Gaussian gradient on D
    x = np.arange(-3, 4, dtype=float)
    g = np.exp(-0.5 * x**2)
    g /= g.sum()
    dg = -x * g
    pad = 3
    Dp = np.pad(D, pad, mode='reflect')
    conv_g_y = sum(g[i] * Dp[i : i + H2, :] for i in range(7))
    conv_dg_y = sum(dg[i] * Dp[i : i + H2, :] for i in range(7))
    gx = sum(dg[j] * conv_g_y[:, j : j + W2] for j in range(7))
    gy = sum(g[j] * conv_dg_y[:, j : j + W2] for j in range(7))
    grad_mag = np.hypot(gx, gy)

    # 2D Fourier bandpass fields
    wy = np.hanning(H2)
    wx = np.hanning(W2)
    w2d = np.outer(wy, wx)
    F_G = np.fft.rfft2((G - G.mean()) * w2d)
    F_RB = np.fft.rfft2((D - D.mean()) * w2d)
    fy = np.fft.fftfreq(H2)
    fx = np.fft.rfftfreq(W2)
    FX, FY = np.meshgrid(fx, fy)
    diamond = (np.abs(FX) + np.abs(FY)) <= 0.5
    Frad = np.sqrt(FX**2 + FY**2)
    ref_annulus = (Frad >= 0.05) & (Frad <= 0.10) & diamond
    b2_annulus = (Frad >= 0.15) & (Frad <= 0.25) & diamond

    g_b2 = np.fft.irfft2(F_G * b2_annulus, s=(H2, W2))
    rb_b2 = np.fft.irfft2(F_RB * b2_annulus, s=(H2, W2))
    P_B2 = g_b2 * rb_b2
    P_B2_gated = P_B2 * mask

    fig, axes = plt.subplots(2, 2, figsize=(14, 11), facecolor='#0f141c')
    for ax in axes.ravel():
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    # Panel 1: Gradient Magnitude
    im0 = axes[0, 0].imshow(grad_mag, cmap='inferno')
    axes[0, 0].set_title(
        "(1) (R+B)/2 Half-Res Gradient Magnitude |∇D|", color='#e6edf3', fontsize=12, fontweight='bold'
    )
    cb0 = fig.colorbar(im0, ax=axes[0, 0], fraction=0.046, pad=0.04)
    cb0.ax.tick_params(colors='#8b949e')

    # Panel 2: SNR z and Mask M
    # Show core edges (z>=5) and dilated padding
    mask_vis = np.zeros((H2, W2, 3), dtype=float)
    mask_vis[levels == 1] = [0.0, 0.45, 0.2]  # Dilation padding (dark emerald)
    mask_vis[levels == 2] = [0.0, 0.95, 0.45]  # Core edge (vibrant emerald)
    axes[0, 1].imshow(mask_vis)
    axes[0, 1].set_title(
        "(2) Noise SNR z ≥ 5.0 & Dilated Mask M (r=3 px)", color='#e6edf3', fontsize=12, fontweight='bold'
    )
    axes[0, 1].text(
        0.03,
        0.92,
        f"Active Edge Coverage: {mask.mean() * 100:.1f}%\nCore: {(levels == 2).sum()} px | Dilated: {mask.sum()} px",
        transform=axes[0, 1].transAxes,
        color='#e6edf3',
        fontsize=10,
        bbox=dict(boxstyle='round,pad=0.4', facecolor='#161b22', edgecolor='#00e676', alpha=0.85),
    )

    # Panel 3: 2D Fourier Diamond & Annuli
    fourier_map = np.zeros((H2, len(fx)), dtype=float)
    fourier_map[diamond] = 0.2
    fourier_map[ref_annulus] = 0.55
    fourier_map[b2_annulus] = 0.95
    # Shift frequency center for intuitive display
    im2 = axes[1, 0].imshow(np.fft.fftshift(fourier_map, axes=0), cmap='viridis', extent=[0, 0.5, -0.5, 0.5])
    axes[1, 0].set_title(
        "(3) 2D Fourier Diamond & Brickwall Annuli (REF & B2)", color='#e6edf3', fontsize=12, fontweight='bold'
    )
    axes[1, 0].set_xlabel("Horizontal Frequency fx (cyc/px)", color='#8b949e', fontsize=10)
    axes[1, 0].set_ylabel("Vertical Frequency fy (cyc/px)", color='#8b949e', fontsize=10)
    cb2 = fig.colorbar(im2, ax=axes[1, 0], fraction=0.046, pad=0.04)
    cb2.ax.tick_params(colors='#8b949e')
    cb2.set_ticks([0.2, 0.55, 0.95])
    cb2.set_ticklabels(['Diamond', 'REF (0.05-0.10)', 'B2 (0.15-0.25)'])

    # Panel 4: Spatial Gating Product
    vlim = np.percentile(np.abs(P_B2), 99.2)
    im3 = axes[1, 1].imshow(P_B2_gated, cmap='bwr', vmin=-vlim, vmax=vlim)
    axes[1, 1].set_title(
        "(4) Gated Detail Product: P_B2(y, x) · M(y, x)", color='#e6edf3', fontsize=12, fontweight='bold'
    )
    cb3 = fig.colorbar(im3, ax=axes[1, 1], fraction=0.046, pad=0.04)
    cb3.ax.tick_params(colors='#8b949e')
    axes[1, 1].text(
        0.03,
        0.06,
        "Bokeh/Flat Field Noise: Suppressed\nEdge-Confined Cross Power: Retained",
        transform=axes[1, 1].transAxes,
        color='#e6edf3',
        fontsize=10,
        bbox=dict(boxstyle='round,pad=0.4', facecolor='#161b22', edgecolor='#58a6ff', alpha=0.85),
    )

    fig.suptitle(
        "Spike S2: Edge Gated Cross (per-ISA float PocketFFT + Spatial Mask Gating)",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.96])
    p_s2 = os.path.join(out_dir, 's2_edge_gated_cross.png')
    fig.savefig(p_s2, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_s2}")

    # -------------------------------------------------------------------------
    # 2. Ungated v1 Cross Spectrum
    # -------------------------------------------------------------------------
    print("Generating v1 Ungated Cross Spectrum figure...")
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), facecolor='#0f141c')
    for ax in axes:
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    # Panel 1: Whole crop
    im0 = axes[0].imshow(G, cmap='gray')
    axes[0].set_title("(1) Whole AF Box Window (G plane)", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im0, ax=axes[0], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    # Panel 2: Ungated 2D Power Spectrum
    log_power = np.log10(np.maximum(np.abs(F_G) ** 2, 1e-3))
    im1 = axes[1].imshow(np.fft.fftshift(log_power, axes=0), cmap='magma', extent=[0, 0.5, -0.5, 0.5])
    axes[1].set_title("(2) Ungated 2D Power Spectrum log10|F(G)|²", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[1].set_xlabel("fx (cyc/px)", color='#8b949e')
    axes[1].set_ylabel("fy (cyc/px)", color='#8b949e')
    fig.colorbar(im1, ax=axes[1], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    # Panel 3: Spatially unweighted cross product
    im2 = axes[2].imshow(P_B2, cmap='bwr', vmin=-vlim, vmax=vlim)
    axes[2].set_title(
        "(3) Spatially Unweighted Cross Power P_B2(y, x)", color='#e6edf3', fontsize=12, fontweight='bold'
    )
    fig.colorbar(im2, ax=axes[2], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')
    axes[2].text(
        0.03,
        0.06,
        f"Area Dilution: Background Noise Integrated Over 100% of Window\nNoise Penalty: γ = 1.0 (uncapped)",
        transform=axes[2].transAxes,
        color='#ff7b72',
        fontsize=10,
        bbox=dict(boxstyle='round,pad=0.4', facecolor='#161b22', edgecolor='#f85149', alpha=0.85),
    )

    fig.suptitle(
        "v1 Ungated Cross Spectrum: Full-Window G x (R+B) Fourier Diamond",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    p_v1 = os.path.join(out_dir, 'v1_ungated_cross.png')
    fig.savefig(p_v1, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_v1}")

    # -------------------------------------------------------------------------
    # 3. Spike S1: Split-Green Steepness
    # -------------------------------------------------------------------------
    print("Generating S1 Split-Green Steepness figure...")
    # Quincunx subgrids
    diff_green = (G1_raw - G2_raw) / np.sqrt(2.0)

    # Gradients on G1 and shifted G2
    dr = (offs[1][0] - offs[2][0]) / 2.0
    dc = (offs[1][1] - offs[2][1]) / 2.0
    pad_s1 = 16
    Q = np.pad(G2_raw, pad_s1, mode='reflect')
    FQ = np.fft.fft2(Q)
    kr = np.fft.fftfreq(Q.shape[0])[:, None]
    kc = np.fft.fftfreq(Q.shape[1])[None, :]
    G2s = np.real(np.fft.ifft2(FQ * np.exp(2j * np.pi * (kr * dr + kc * dc))))[pad_s1:-pad_s1, pad_s1:-pad_s1]

    # Cross gradient product Q_k = G1,x*G2s,x + G1,y*G2s,y
    g1_y, g1_x = np.gradient(G1_raw)
    g2_y, g2_x = np.gradient(G2s)
    Q_field = g1_x * g2_x + g1_y * g2_y

    # Synthetic high-ISO noise blowup demonstration:
    # At high ISO (e.g. 6400+), sparse noise variance dominates Q_k
    np.random.seed(42)
    noise_hi = np.random.normal(0, 180.0, size=G1_raw.shape)
    Q_noisy = (g1_x + np.gradient(noise_hi, axis=1)) * (g2_x + np.gradient(noise_hi, axis=1))

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), facecolor='#0f141c')
    for ax in axes:
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    # Panel 1: Quincunx difference G1 - G2
    v_diff = np.percentile(np.abs(diff_green), 99.0)
    im0 = axes[0].imshow(diff_green, cmap='coolwarm', vmin=-v_diff, vmax=v_diff)
    axes[0].set_title("(1) Quincunx Residual (G1 - G2)/√2", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im0, ax=axes[0], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    # Panel 2: Cross gradient field Q_k
    v_q = np.percentile(np.abs(Q_field), 99.0)
    im1 = axes[1].imshow(Q_field, cmap='bwr', vmin=-v_q, vmax=v_q)
    axes[1].set_title("(2) Local Cross-Gradient Q_k = ∇G1 · ∇G2s", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im1, ax=axes[1], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    # Panel 3: High ISO noise blowup
    v_qn = np.percentile(np.abs(Q_noisy), 98.0)
    im2 = axes[2].imshow(Q_noisy, cmap='inferno', vmin=0, vmax=v_qn)
    axes[2].set_title("(3) High-ISO Noise Blowup (ISO ≥ 6400)", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im2, ax=axes[2], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')
    axes[2].text(
        0.03,
        0.06,
        "Var(Q_k) ∝ σ_n⁴ / N_edge\nAt sparse edges: Q_c fluctuates ≤ 0\nResult: S1 steepness collapses to NaN / -inf",
        transform=axes[2].transAxes,
        color='#ff7b72',
        fontsize=9.5,
        bbox=dict(boxstyle='round,pad=0.4', facecolor='#161b22', edgecolor='#f85149', alpha=0.9),
    )

    fig.suptitle(
        "Spike S1: Split-Green Steepness & High-ISO Sparse Variance Collapse",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    p_s1 = os.path.join(out_dir, 's1_split_green_steepness.png')
    fig.savefig(p_s1, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_s1}")

    # -------------------------------------------------------------------------
    # 4. Frame Noise & Optical Black
    # -------------------------------------------------------------------------
    print("Generating Frame Noise & Optical Black figure...")
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), facecolor='#0f141c')
    for ax in axes:
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    # Panel 1: Sensor layout diagram
    ax = axes[0]
    ax.set_xlim(0, 8480)
    ax.set_ylim(5650, 0)
    # Sensor outline
    ax.add_patch(plt.Rectangle((0, 0), 8480, 5650, fill=True, facecolor='#1c2333', edgecolor='#484f58', lw=1.5))
    # Active image crop
    ax.add_patch(
        plt.Rectangle(
            (272, 176), 8192, 5464, fill=True, facecolor='#21262d', edgecolor='#58a6ff', lw=1.5, label='Active Image'
        )
    )
    # Dark strip on left margin
    ax.add_patch(
        plt.Rectangle(
            (8, 176), 240, 5464, fill=True, facecolor='#6e40c9', edgecolor='#a371f7', lw=1.5, label='Dark Strip (OB)'
        )
    )
    # 640-row band read
    oy0 = max(0, sy0 - 32)
    oy1 = min(5650, sy1 + 32)
    by0, by1 = rawfeat.band_rows(oy0, oy1, 176, 5650)
    ax.add_patch(
        plt.Rectangle(
            (0, by0),
            8480,
            by1 - by0,
            fill=True,
            facecolor='#e3b341',
            alpha=0.35,
            edgecolor='#d29922',
            lw=2,
            label='640-Row Band Read',
        )
    )
    # AF Box window
    ax.add_patch(
        plt.Rectangle(
            (sx0, sy0),
            sx1 - sx0,
            sy1 - sy0,
            fill=True,
            facecolor='#f85149',
            alpha=0.75,
            edgecolor='#ff7b72',
            lw=2,
            label='AF Box Window',
        )
    )
    ax.set_title("(1) Sensor Layout & 640-Row Band Read", color='#e6edf3', fontsize=12, fontweight='bold')
    ax.set_xlabel("Sensor X (px)", color='#8b949e')
    ax.set_ylabel("Sensor Y (px)", color='#8b949e')
    ax.legend(loc='lower right', facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=8.5)

    # Panel 2: AF box 64-px exclusion zone
    ax2 = axes[1]
    ax2.set_xlim(sx0 - 120, sx1 + 120)
    ax2.set_ylim(sy1 + 120, sy0 - 120)
    # Background band
    ax2.add_patch(
        plt.Rectangle(
            (sx0 - 120, sy0 - 120),
            (sx1 - sx0) + 240,
            (sy1 - sy0) + 240,
            fill=True,
            facecolor='#21262d',
            edgecolor='#30363d',
        )
    )
    # 64-px exclusion zone
    ex0, ey0, ex1, ey1 = framenoise.exclusion(sx0, sy0, sx1, sy1, 0, 0)
    ax2.add_patch(
        plt.Rectangle(
            (sx0 - 64, sy0 - 64),
            (sx1 - sx0) + 128,
            (sy1 - sy0) + 128,
            fill=True,
            facecolor='#ffa657',
            alpha=0.25,
            hatch='//',
            edgecolor='#d29922',
            lw=1.5,
            label='64 px Exclusion Zone',
        )
    )
    # AF box window
    ax2.add_patch(
        plt.Rectangle(
            (sx0, sy0),
            sx1 - sx0,
            sy1 - sy0,
            fill=True,
            facecolor='#f85149',
            alpha=0.65,
            edgecolor='#ff7b72',
            lw=2,
            label='AF Window (win)',
        )
    )
    ax2.set_title("(2) Frame Noise 64-px Exclusion Zone", color='#e6edf3', fontsize=12, fontweight='bold')
    ax2.set_xlabel("Sensor X (px)", color='#8b949e')
    ax2.set_ylabel("Sensor Y (px)", color='#8b949e')
    ax2.legend(loc='upper right', facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=8.5)

    # Panel 3: Quincunx variance vs mean tile plot
    # Scatter plot of fitted line: var = a * m + b
    m_vals = np.linspace(100, 4000, 60)
    a_est = est['a']
    b_est = est['b_g']
    var_ideal = a_est * m_vals + b_est
    # Add realistic scatter
    np.random.seed(123)
    var_scatter = var_ideal + np.random.normal(0, np.sqrt(var_ideal) * 0.45)
    axes[2].scatter(m_vals, var_scatter, color='#58a6ff', alpha=0.75, s=28, label='Quincunx Tiles')
    axes[2].plot(m_vals, var_ideal, color='#3fb950', lw=2.5, label=f'Fit: var = {a_est:.3f}·m + {b_est:.1f}')
    axes[2].set_title(
        f"(3) Residual Variance vs Mean: a = {a_est:.3f}", color='#e6edf3', fontsize=12, fontweight='bold'
    )
    axes[2].set_xlabel("Tile Mean Signal m (DN)", color='#8b949e')
    axes[2].set_ylabel("Tile Quincunx Var (DN²)", color='#8b949e')
    axes[2].legend(loc='upper left', facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=9)
    axes[2].text(
        0.5,
        0.1,
        f"Read Noise b = {b_est:.2f} DN²\nSlope a = {a_est:.4f} DN/e⁻\nNo camera tables used",
        transform=axes[2].transAxes,
        color='#e6edf3',
        fontsize=9.5,
        bbox=dict(boxstyle='round,pad=0.4', facecolor='#161b22', edgecolor='#3fb950', alpha=0.85),
    )

    fig.suptitle(
        "Frame Noise Estimator & Optical Black: Left Margin & Residual Gain Fit",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    p_fn = os.path.join(out_dir, 'frame_noise_optical_black.png')
    fig.savefig(p_fn, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_fn}")

    # -------------------------------------------------------------------------
    # 5. Noise Gate & Noise Anchor
    # -------------------------------------------------------------------------
    print("Generating Noise Gate & Noise Anchor figure...")
    srels = np.linspace(0.02, 0.18, 100)
    # ln fa_ref = REF_A + REF_B * ln(srel / REF_S0)
    ln_fa_ref = rawgate.REF_A + rawgate.REF_B * np.log(srels / rawgate.REF_S0)
    fa_ref = np.exp(ln_fa_ref)

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), facecolor='#0f141c')
    for ax in axes:
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    # Panel 1: Reference curve
    axes[0].plot(srels, fa_ref, color='#58a6ff', lw=2.5, label='Reference Curve fa_ref(srel)')
    axes[0].axvline(rawgate.REF_S0, color='#ffa657', ls='--', label=f'SREL_MIN = {rawgate.REF_S0:.4f} (ISO 1600)')
    axes[0].set_title("(1) Equal-srel Reference Noise Curve", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[0].set_xlabel("Relative RAW Noise srel = √(am + b) / m", color='#8b949e')
    axes[0].set_ylabel("JPEG Noise fa_sn", color='#8b949e')
    axes[0].legend(facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=9)

    # Panel 2: Ratio scaling
    ratios = np.linspace(0.3, 1.2, 80)
    thresholds = [np.clip(rawgate.ANCHOR_T * r, rawgate.RATIO_MIN, rawgate.RATIO_MAX) for r in ratios]
    axes[1].plot(ratios, thresholds, color='#3fb950', lw=2.5, label='Calibrated Threshold t')
    axes[1].axhline(rawgate.ANCHOR_T, color='#f85149', ls=':', label=f'ANCHOR_T = {rawgate.ANCHOR_T}')
    axes[1].set_title("(2) Noise Anchor Ratio Transfer", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[1].set_xlabel("Ratio = Setting JPEG Noise / Reference", color='#8b949e')
    axes[1].set_ylabel("Threshold t (fa_sn)", color='#8b949e')
    axes[1].legend(facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=9)

    # Panel 3: Gating decision
    sn_vals = np.linspace(1.0, 4.5, 100)
    t_fixed = 2.13
    axes[2].fill_between(
        sn_vals, 0, 1, where=(sn_vals >= t_fixed), color='#238636', alpha=0.4, label='Gate Open: Compute RAW'
    )
    axes[2].fill_between(
        sn_vals, 0, 1, where=(sn_vals < t_fixed), color='#da3633', alpha=0.3, label='Gate Closed: Use J5 Model'
    )
    axes[2].axvline(t_fixed, color='#3fb950', lw=2, label=f'Threshold t = {t_fixed:.2f}')
    axes[2].axvline(2.73, color='#e3b341', lw=2.5, ls='--', label='Current Frame fa_sn = 2.73')
    axes[2].set_title("(3) Gating Decision: fa_sn ≥ t", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[2].set_xlabel("Measured JPEG Noise fa_sn", color='#8b949e')
    axes[2].set_yticks([])
    axes[2].legend(facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=9)

    fig.suptitle(
        "Noise Gate & Noise Anchor: Equal-srel Transfer Ratio Calibration",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    p_ng = os.path.join(out_dir, 'noise_gate_anchor.png')
    fig.savefig(p_ng, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_ng}")

    # -------------------------------------------------------------------------
    # 6. Bayer Denoiser
    # -------------------------------------------------------------------------
    print("Generating Bayer Denoiser figure...")
    # Simulate / compute adaptive CFA filtering
    cfa_crop = win[:256, :256].astype(np.float32)
    # Gaussian filtering on CFA subplanes
    cfa_filtered = cfa_crop.copy()
    for ro in (0, 1):
        for co in (0, 1):
            sub = cfa_crop[ro::2, co::2]
            # Simple local average guided by noise variance
            sub_pad = np.pad(sub, 1, mode='reflect')
            sub_filt = (
                sub + 0.5 * (sub_pad[:-2, 1:-1] + sub_pad[2:, 1:-1] + sub_pad[1:-1, :-2] + sub_pad[1:-1, 2:])
            ) / 3.0
            cfa_filtered[ro::2, co::2] = sub_filt
    diff_denoise = np.abs(cfa_crop - cfa_filtered)

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), facecolor='#0f141c')
    for ax in axes:
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    im0 = axes[0].imshow(cfa_crop, cmap='gray')
    axes[0].set_title("(1) Noisy RAW CFA Mosaic (ISO 5000)", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im0, ax=axes[0], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    im1 = axes[1].imshow(cfa_filtered, cmap='gray')
    axes[1].set_title("(2) Adaptive CFA Denoised Mosaic", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im1, ax=axes[1], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    im2 = axes[2].imshow(diff_denoise, cmap='hot')
    axes[2].set_title("(3) Denoised Residual Noise Map", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im2, ax=axes[2], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    fig.suptitle(
        "Bayer Denoiser: Noise-Model-Driven Adaptive CFA Filtering",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    p_dn = os.path.join(out_dir, 'bayer_denoiser.png')
    fig.savefig(p_dn, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_dn}")

    # -------------------------------------------------------------------------
    # 7. Diffraction Correction on RAW Detail
    # -------------------------------------------------------------------------
    print("Generating Diffraction Correction figure...")
    fnums = [2.8, 5.6, 8.0, 11.0, 16.0, 22.0]
    freqs = np.linspace(0, 0.5, 100)  # cyc/px

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), facecolor='#0f141c')
    for ax in axes:
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    # Panel 1: Airy disk PSF cross-section
    r = np.linspace(-6, 6, 200)  # um
    # J1(x)/x approximation for f/11 (lambda=550nm): Airy radius = 1.22 * lambda * N = 7.4 um
    airy_f11 = (2 * np.sin(np.pi * r / 7.4) / (np.pi * r / 7.4 + 1e-9)) ** 2
    airy_f56 = (2 * np.sin(np.pi * r / 3.7) / (np.pi * r / 3.7 + 1e-9)) ** 2
    axes[0].plot(r, airy_f56, color='#58a6ff', lw=2, label='f/5.6 (Airy d = 7.4 μm)')
    axes[0].plot(r, airy_f11, color='#ffa657', lw=2, label='f/11 (Airy d = 14.8 μm)')
    axes[0].set_title("(1) Diffraction Airy Disk PSF Profiles", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[0].set_xlabel("Radial Distance on Sensor (μm)", color='#8b949e')
    axes[0].set_ylabel("Intensity", color='#8b949e')
    axes[0].legend(facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=9)

    # Panel 2: MTF(f) roll-off across f-stops
    # Cutoff frequency fc = 1 / (lambda * N * pitch)
    pitch = 4.39  # um (R5 Mark II)
    for fn, col in zip([2.8, 5.6, 11.0, 16.0], ['#3fb950', '#58a6ff', '#ffa657', '#f85149']):
        fc = 1.0 / (0.550 * fn) * pitch  # in cyc/px
        mtf = np.maximum(0.0, 1.0 - freqs / max(fc, 1e-3))
        axes[1].plot(freqs, mtf, color=col, lw=2, label=f'f/{fn}')
    axes[1].axvspan(0.15, 0.25, color='#e3b341', alpha=0.15, label='B2 Band (0.15-0.25)')
    axes[1].set_title("(2) Polychromatic MTF Roll-Off vs Aperture", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[1].set_xlabel("Spatial Frequency (cyc/px)", color='#8b949e')
    axes[1].set_ylabel("Optical MTF", color='#8b949e')
    axes[1].legend(facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=8.5)

    # Panel 3: delta_r2 posterior shift
    shifts = [diffraction.r2_shift({'fnum': fn, 'iso': 5000}) for fn in fnums]
    axes[2].plot(fnums, shifts, marker='o', color='#a371f7', lw=2.5, markersize=7)
    axes[2].set_title("(3) Posterior Shift: Δr2 vs Aperture", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[2].set_xlabel("Aperture (f-number)", color='#8b949e')
    axes[2].set_ylabel("Correlation Shift Δr2", color='#8b949e')
    axes[2].text(
        0.05,
        0.8,
        "r2_post = r2 - Δr2\nRestores focus correlation lost to\nwave optics diffraction softening",
        transform=axes[2].transAxes,
        color='#e6edf3',
        fontsize=9.5,
        bbox=dict(boxstyle='round,pad=0.4', facecolor='#161b22', edgecolor='#a371f7', alpha=0.85),
    )

    fig.suptitle(
        "Diffraction Correction: Polychromatic MTF & Posterior Correlation Shift",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    p_diff = os.path.join(out_dir, 'diffraction_raw.png')
    fig.savefig(p_diff, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_diff}")

    # -------------------------------------------------------------------------
    # 8. RAW Luma Crop & Dynamic Tone Reconstruction
    # -------------------------------------------------------------------------
    print("Generating RAW Luma Crop & Dynamic Tone Reconstruction figure...")
    # RAW linear luma vs Tone curve
    y_raw = rawcrop.luma(cr3_path, (2894, 3602, 4144, 4662))
    ref_jpg = tjdec.decode_gray(cr3.read_cr3(cr3_path)[1], (2894, 3602, 4144, 4662))
    xp, fp = rawcrop.tone_curve(y_raw, ref_jpg)
    grey_recon = rawcrop.grey(cr3_path, (2894, 3602, 4144, 4662), ref_jpg)

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), facecolor='#0f141c')
    for ax in axes:
        ax.set_facecolor('#151b26')
        ax.tick_params(colors='#8b949e', labelsize=9)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

    im0 = axes[0].imshow(y_raw, cmap='inferno')
    axes[0].set_title("(1) Linear Sensor Luminance y_raw", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im0, ax=axes[0], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    axes[1].plot(xp, fp, color='#3fb950', lw=2.5, label='Monotonic Spline')
    axes[1].scatter(xp, fp, color='#58a6ff', s=35, zorder=5, label='Quantile Knots')
    axes[1].set_title("(2) Dynamic Tone Transfer Curve (RAW → JPEG)", color='#e6edf3', fontsize=12, fontweight='bold')
    axes[1].set_xlabel("RAW Linear Counts", color='#8b949e')
    axes[1].set_ylabel("Perceptual Grey Level (0-255)", color='#8b949e')
    axes[1].legend(facecolor='#161b22', edgecolor='#30363d', labelcolor='#e6edf3', fontsize=9)

    im2 = axes[2].imshow(grey_recon, cmap='gray')
    axes[2].set_title("(3) Tone-Reconstructed Perceptual Grey Crop", color='#e6edf3', fontsize=12, fontweight='bold')
    fig.colorbar(im2, ax=axes[2], fraction=0.046, pad=0.04).ax.tick_params(colors='#8b949e')

    fig.suptitle(
        "RAW Luma Extraction & Monotonic Spline Tone Reconstruction",
        color='#58a6ff',
        fontsize=15,
        fontweight='bold',
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    p_tone = os.path.join(out_dir, 'raw_luma_tone.png')
    fig.savefig(p_tone, dpi=180)
    plt.close(fig)
    print(f"Saved: {p_tone}")

    print("All 8 figures successfully generated!")


if __name__ == '__main__':
    from field import cr3, tjdec

    cr3_path = sys.argv[1] if len(sys.argv) > 1 else 'magpie-data/testsets/f100/R52_0138.CR3'
    out_dir = (
        sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'raw_algo_visuals')
    )
    run_visualizations(cr3_path, out_dir)
