# Signal gate for RAW Edge Width and RAW Detail (eagle, 2026-10-25)

Brief: magpie, 2026-10-25. Data: the 2026-10-25 stack card (44 kept stacks, 880 frames, R5 Mark II, 280 mm f/4, ISO 800-51200),
stored scores `<magpie-data>/sparrow-stackcard-falloff/scores/`, frame-0 camera AF box per stack. Labels: per stack the Burst
Octaves peak frame(s) (`analysis-scripts/stackcard/labels.json`, `x0_bl_rel`): an **owner-endorsed reference, not per-frame owner
ratings**. sharp = peak frames (44), soft = frames >= 4 after the last peak (633). 8 scenes (`falloff_card.scenes_of`). Diagnostic
frames: **owner labels**, acceptance check only, nothing set on them. Scripts: `notes/eagle/proto/2026-10-25-sg-*.py`; outputs
`<magpie-data>/eagle-signal-gate/`.

## 0. Answer

1. **Why RAW Edge Width fails on blank defocus.** Not a missing gate alone: the estimator is biased there. The mask selects the
   pixels where *both* green planes' noise gradients pass the threshold in the same direction, then sums the G1 x G2 products on
   those same pixels. Conditioned on that selection the noise products are no longer zero-mean, and the bias is largest at the
   finest scale, so L1 = ln(E_f / E_m) runs past the step table; `s_from_step_L1` clips it to 0.40 px and, since every
   leave-one-out solve clips too, the jackknife se collapses to its 0.03 floor: the most confident reading on the card is an
   artefact. merged27 then takes x_E >= 0.70 as "in-focus edge proof" and scores the frame at the system limit (S 100).
2. **RAW Detail rebound** is noise around its floor: its z is not normalised for the Hann window (null SD 1.8-2.0, not 1), and
   the G x RB cross spectrum carries a positive offset that the G1 x G2 spectrum does not (deep-tail median z_B2 2.45 where the
   green-pair fine SNR is < 1.5; cause inferred, not shown: noise shared by horizontally adjacent pixels).
3. **The shared gate**: z_f, the fine-band [0.08, 0.25] cy/sensor-px detection SNR of the structure G1 and G2 share over the
   target (the stored Detail SNR `tdf` = log10 max(z_f, 0.3)); null N(0, 1) (checked); a reading counts only when z_f >= 3
   (false-alarm 0.13 % per target on pure noise, the Empty Target's K_SD). It removes the U from both readings (rebound > 60 %:
   EW 24 -> 1 stack, RD 9 -> 1) at a cost of 1 of 44 in-focus frames (ISO 51200, z_f 1.6). It passes every owner-sharp
   diagnostic frame (min z_f 7.1) and withholds 0805 (owner: soft; z_f 2.1).
4. **The fix that adds information is in the estimator, not the gate**: detect the edge core on the R and B planes (noise
   independent of G1, G2) and keep the G1 x G2 energies (variant x). Ungated it already has no U (rebound median 0.17, 2/26 >
   60 %) and loses no in-focus frame; with the step profile held at p = 0.5 (variant x5, post hoc) it is the best single reading
   on the card after Burst Octaves.
5. **Owner's question** ("will the algos add anything with the gating?"): on this card, gated as they are, **no**: LOSO
   logistic over Box Edges + Spectral Cutoff, +EW gated +0.010 AUC [-0.030, +0.053], +RD gated +0.008 [-0.028, +0.050] (8 scenes,
   677 rows); what the gate carries is the Detail SNR `tdf` that Stage A already has (+0.023 [-0.008, +0.056]). RAW Edge Width
   with the independent-plane mask does add: +0.033 [-0.003, +0.061] (x), +0.044 [+0.003, +0.072] (x5, post hoc, the only arm
   whose CI clears 0). RAW Detail adds nothing in any form. These are card numbers on a Burst Octaves reference; the pair-set test
   (section 6) decides.

## 1. Code: why the no-edge state fails and why ew_s pins at 0.40

| Step | numpy `field/rawedge.py` | C++ `sharplib/src/rawedge.cpp` | Effect on blank defocus |
|---|---|---|---|
| Threshold rule: lowest t with n_op / n_al <= 0.05 and n_al >= 1 | 224-230 | 385 | passes on faint real low-frequency structure (stack 25 f19: 318 aligned, 5 opposed) |
| State: none only if n_al < MIN_CORE (20); texture if share > 0.5 | 243-246 | 397-398 | 'edge' with 0.14 % core share; no test that the structure is *fine* |
| Band = core dilated 5 px, energies on it (same noise as detection) | 238, 247, 379 | | selection bias in E_f (below) |
| Only check on the energies: E_f > E_m > E_c > 0 | 306 | 149 | no significance test |
| L1 clipped to the table end, s = 0.40 px | 299 | 133-137 | a bound reported as a value |
| se = max(jackknife, 0.03); all LOO clipped -> 0 -> 0.03 | 327-333, 58 | 508, 37 | the pinned artefact has the smallest se |
| merged27: x_E >= 0.70 (or texture, or a tile) = in-focus proof, s_eff = s 2^-se | `field/merged.py` 746-757 | | x_E = 1.32 -> u = log2 max(D_PIX, airy) -> S 100 |

Replay of stack 25 (ISO 800), `proto/2026-10-25-sg-diag.py`, numbers identical to the stored C++ readings:

| frame | state, core px | E_f / E_m / E_c z (simulated noise-only SD) | L1 | s px, se | core-only L1 | R/B-detected core, s |
|---|---|---|---|---|---|---|
| 2 (peak) | texture, 205770 | 5358 / 14665 / 18534 | 1.44 (p 1.47) | 1.74, 0.03 | 1.42 | texture 165330, 1.74 |
| 7 | edge, 111981 | 364 / 1792 / 6217 | 0.84 (p 0.55) | 0.71, 0.09 | 0.79 | edge 54172, 0.75 |
| 12 | edge, 10402 | 31 / 223 / 1679 | 0.33 | 2.54, 0.14 | 0.91 | edge 1814, 3.74 |
| 16 | edge, 1024 | 15 / 110 / 718 | 0.56 | 1.45, 0.32 | 1.36 | edge 242, 3.70 (se 1.08) |
| 19 (blank) | edge, 318 | 7.6 / 76 / 574 | 0.87 | 0.40 pinned, 0.03 (262/262 LOO pinned) | 1.43 | none (8 px) |

- The energies are significant: the structure is real but faint and coarse; the core pixels carry a fine-scale excess (core-only
  L1 1.36-1.43 on frames 16-19 against 0.33-0.76 on the rest of the band). Detection on R / B (noise not in the product) removes
  it: frames 12 / 16 read 3.7 px instead of 2.5 / 1.45, frame 19 has no core.
- Mechanism (derived): E[g1_f g2_f | z1_d >= t, z2_d >= t, aligned] = E[g1_f | sel] E[g2_f | sel] > 0 for the noise part, since
  the fine-scale gradient regresses on the detection-scale gradient (overlapping Gaussian-derivative kernels; regression slope
  (2 SD^2)^2 / (SF^2 + SD^2)^2 = 2.97 for SF 0.6, SD 1.5), while E_c's slope is 0.16: the selected noise is step-like at the
  table's sharp end. Synthetic check (`proto/2026-10-25-sg-null.py`, 512 px, blur sd 12 px, contrast 2 %): shipped 1.7-2.5 px
  (truth: off the table, 8), independent detection 2.6-4.0 or lowsnr; the pin itself was not reproduced synthetically (the real
  frame has more threshold-level core px).
- Texture to edge switch (stack 25 frame 6 -> 7, 1.11 -> 0.71 px): the state is a label (core share > 0.5); the jump is the profile
  exponent p, fitted from L2 = ln(E_m / E_c), falling from 1.47 (in focus) to 0.55 at frame 7 and 0.5 from frame 8 on: blur
  removes fine energy while coarse energy persists, the model reads that as a step (p 0.5) and stops shrinking L1, so slightly
  defocused frames read sharper than the in-focus texture. The same p correction is why in-focus frames read 1.3-2.3 px (median
  1.83, 44 peak frames), far above the optics: on texture p ~ 1.3-1.5 shrinks L1 by 0.34-0.38.

RAW Detail (`field/rawfeat.py`): G x RB cross spectrum, Hann window, z_B2 = S_B2 / sqrt(vpb n_B2) (216-219) without the window's
bin-correlation factor; floor 0.3 (71, 225); the fx = 0 / fy = 0 lines are kept (checked: they carry < 4 % of the band on stack 25,
not the cause). Null on synthetic noise: mean -0.26..+0.05, SD 1.81-2.02 (kappa_Hann 1.944). On 300 deep-tail card frames
(frame >= 10, z_f < 1.5): z_B2 median 2.45, 18 % at the floor, 40 % >= 3, 14 % >= 3 kappa: a positive offset of about 2.5 that
G1 x G2 does not show, plus the noise. The rebound statistic (tail mean minus the minimum) is positive for noise by construction.

## 2. The gate

- **Quantity.** Does the target contain fine structure the two green planes share, above the frame's own noise? Both readings
  estimate blur from fine content (RAW Detail: power at 0.15-0.25 cy/px; RAW Edge Width: the SF 0.6 half px gradient energy,
  passband peak ~0.13 cy/sensor px, against SM 1.5); without shared fine structure their numerators are noise or bias.
- **Statistic.** z_f = S_f / SD_f. S_f = sum over FFT bins with 0.08 <= |f| <= 0.25 cy/sensor px, fx != 0, fy != 0, of
  Re(F1 conj(F2 shifted onto G1)) / (N sum w^2), G planes detrended, Tukey 0.25 window (DN^2). SD_f = kappa sigma^2 sqrt(n_f) / N,
  sigma^2 = a m + b (Frame Noise slope a, Dark Strip read variance b, plane mean m), kappa = sqrt(N sum w^4 / (sum w^2)^2) = 1.16.
  Dimensionless. Already computed and stored (`field/emptytarget.py` 211-227, `tdf`); no new pass.
- **Null.** Independent plane noise: N(0, 1). Checked (200 + 200 + 50 synthetic windows, Poisson-Gaussian, three noise lines):
  mean -0.19..+0.05, SD 0.92-0.98, P(z_f >= 3) 0-0.5 %.
- **Margin.** z_f >= 3: one-sided false-alarm 0.13 % per target (Gaussian); the Empty Target's K_SD. Set from the null only.
  Band edges are in cycles per sensor px, so they scale with the body's pitch.
- **Not a penalty.** A failed gate means "no reading" for these two readings; the frame's Detail SNR and Spectral Cutoff, which
  already see the missing fine band, carry the blur. Noise only sets whether a reading exists (owner rule).
- **Shared-pattern caveat.** Noise G1 and G2 share is invisible to z_f (green-pair rule 5). On the card no positive offset was
  seen in z_f's deep tail (stack 25 f14-19: z_f 0.3-3.1).
- **RAW Edge Width needs two more changes**, gate or not: (a) detect the core on planes whose noise is not in the energy (R and B,
  or more generally disjoint planes), (b) report an L1 past the table end as a bound (s <= 0.40 px) and take se from the unclipped
  L1 (or flag it), never as a 0.03 se value. With (a) the reading's own FDR mask behaves as a gate (no core on frame 19; 346 of
  633 soft frames, 0 of 44 in-focus, no reading).
- **Texture vs edge.** Drop the state from the estimator (it is a label); the issue is p. Two options, to be decided on pairs:
  keep p (texture-aware, resolution at the sharp end, wide in-focus values, the blurred-line guard of 5c) or hold p = 0.5 (step
  model: monotone on the card, but 25 of 44 in-focus frames sit at the 0.40 floor, i.e. a censored "sharper than any step" reading
  with no order among sharp frames, and the blurred-line guard is lost). Not both mixed by a state switch.

## 3. Card results (stack bootstrap, 400 draws)

Rebound = magpie's tail rebound (frames from the BO peak on, >= 8 readings). AUC read = frames with a reading; AUC miss = a
frame without a reading ranks as softest. EWr (replayed shipped) equals EW to every printed digit.

All bands, 44 stacks:

| reading | rebound med (stacks) | > 60 % | Spearman vs BO med (stacks) | peak within 1 of BO | AUC read [95 % CI] (sharp/soft) | AUC miss [95 % CI] | in-focus lose | soft no reading |
|---|---|---|---|---|---|---|---|---|
| EW shipped | 1.31 (36) | 24 | -0.22 (44) | 10/44 | 0.748 [0.651, 0.828] (44/425) | 0.831 [0.779, 0.885] | 0/44 | 208/633 |
| EW gated | 0.17 (7) | 1 | +0.76 (36) | 30/44 | 0.783 [0.593, 0.900] (43/103) | 0.952 [0.909, 0.982] | 1/44 | 530/633 |
| RD shipped | 0.30 (42) | 9 | +0.64 (44) | 39/44 | 0.868 [0.790, 0.927] (44/633) | 0.868 [0.800, 0.930] | 0/44 | 0/633 |
| RD gated | 0.16 (10) | 1 | +0.83 (37) | 41/44 | 0.714 [0.617, 0.828] (43/120) | 0.933 [0.891, 0.969] | 1/44 | 513/633 |
| RD own null (z_B2 / 1.944 >= 3) | 0.19 (11) | 2 | +0.86 (29) | 39/41 | 0.783 [0.687, 0.866] (38/173) | 0.862 [0.787, 0.917] | 6/44 | 460/633 |
| EW x (R/B mask) | 0.17 (26) | 2 | +0.78 (40) | 29/44 | 0.931 [0.879, 0.968] (44/287) | 0.969 [0.948, 0.987] | 0/44 | 346/633 |
| EW x gated | 0.21 (8) | 2 | +0.86 (33) | 35/44 | 0.872 [0.694, 0.973] (43/94) | 0.968 [0.940, 0.992] | 1/44 | 539/633 |
| EW x5 (R/B, p 0.5) | 0.11 (26) | 0 | +0.89 (40) | 40/44 | 0.971 [0.952, 0.989] (44/287) | 0.987 [0.978, 0.995] | 0/44 | 346/633 |
| Spectral Cutoff | 0.02 (44) | 0 | +0.95 (44) | 40/44 | 0.943 [0.909, 0.971] (44/633) | same | 0/44 | 0/633 |
| Burst Octaves (reference) | 0.03 (44) | 0 | +1.00 | 44/44 | 0.983 [0.972, 0.993] | same | 0/44 | 0/633 |

Per ISO band (rebound med, Spearman, peak within 1, AUC miss):

| reading | < 1600 (3 stacks, 3/43) | 1600-5000 (9, 9/129) | >= 6400 (32, 32/461) |
|---|---|---|---|
| EW shipped | 1.20, -0.10, 1/3, 0.729 | 0.39, +0.41, 4/9, 0.810 | 1.54, -0.26, 5/32, 0.847 |
| EW gated | 2.21 (2 stacks), +0.70, 2/3, 0.884 | 0.20 (1), +0.86, 7/9, 0.967 | 0.08 (4), +0.71, 21/32, 0.955 |
| RD shipped | 0.20, +0.78, 3/3, 1.000 | 0.28, +0.71, 9/9, 0.960 | 0.32, +0.50, 27/32, 0.828 |
| RD gated | 0.10, +0.97, 3/3, 1.000 | 0.12, +0.92, 9/9, 0.960 | 0.26, +0.80, 29/32, 0.923 |
| EW x | 0.16, +0.66, 2/3, 0.922 | 0.09, +0.82, 6/9, 0.958 | 0.18, +0.78, 21/32, 0.977 |
| EW x5 | 0.06, +0.92, 2.5/3, 0.988 | 0.04, +0.93, 8.5/9, 0.988 | 0.15, +0.87, 29/32, 0.988 |
| Spectral Cutoff | 0.01, +0.92, 2/3, 1.000 | 0.02, +0.97, 9/9, 0.970 | 0.01, +0.95, 29/32, 0.941 |

In-focus frames losing the reading per band (gate): 0/3, 0/9, 1/32 (stack 10, ISO 51200, frame 0, z_f 1.57). Soft frames to no
reading (EW gated): 30/43, 103/129, 397/461. In-focus z_f: min 1.6, q10 7.3, median 86. EW pinned at 0.40 px: 23 frames, all deep
defocus; the gate passes 1 of them.

Reading the table: the gate kills the U, but the gated readings' *read-only* AUC falls (the soft frames left are the near-peak
ones that still have fine detail), and their "miss" AUC is largely the gate's own discrimination (`tdf` AUC on Box-Edges-missing
rows 0.935). The independent-plane mask improves both columns without discarding in-focus frames.

## 4. Do they add beyond Box Edges + Spectral Cutoff? (owner's question)

LOSO by scene (8 scenes), numpy logistic, ridge 1e-2, 677 rows (44 sharp / 633 soft); paired difference vs base, scene bootstrap
400 (`proto/2026-10-25-sg-addinfo.py`).

| arm | LOSO AUC | diff vs base [95 % CI] | log-loss diff [95 % CI] |
|---|---|---|---|
| base: Box Edges (+ missing), Spectral Cutoff | 0.947 | | (0.114) |
| + gate indicator | 0.959 | +0.012 [-0.025, +0.050] | +0.002 [-0.017, +0.024] |
| + tdf (Detail SNR fine, in Stage A already) | 0.970 | +0.023 [-0.008, +0.056] | +0.020 [-0.014, +0.066] |
| + EW gated | 0.957 | +0.010 [-0.030, +0.053] | +0.035 [-0.016, +0.096] |
| + RD gated | 0.955 | +0.008 [-0.028, +0.050] | +0.026 [-0.003, +0.063] |
| + EW gated + RD gated | 0.948 | +0.001 [-0.039, +0.051] | +0.101 [-0.000, +0.260] |
| + EW shipped | 0.956 | +0.009 [-0.002, +0.016] | -0.002 [-0.011, +0.008] |
| + RD shipped | 0.927 | -0.020 [-0.057, 0.000] | +0.038 [+0.004, +0.100] |
| + EW x | 0.980 | +0.033 [-0.003, +0.061] | -0.010 [-0.045, +0.025] |
| + EW x5 (post hoc) | 0.991 | +0.044 [+0.003, +0.072] | -0.041 [-0.123, +0.033] |
| + tdf + EW x5 | 0.989 | +0.042 [+0.002, +0.071] | -0.033 [-0.098, +0.035] |

Per band, AUC base / +EW x / +EW x5: < 1600 1.000 / 1.000 / 1.000 (46 rows); 1600-5000 0.990 / 0.989 / 0.995 (138); >= 6400
0.932 / 0.979 / 0.991 (493). Box Edges has no reading on 581 of 880 card frames and 520 of 677 labelled rows (7 sharp, 513 soft);
there, AUC (miss = soft): Spectral Cutoff 0.885, tdf 0.935, EW 0.786, EW gated 0.887, RD 0.893, RD gated 0.907, EW x 0.965, EW x5
0.988. Only 7 sharp rows: indicative.

Caveats: the base is near ceiling (0.947) with 44 positives and 8 scenes; the x5 variant was chosen after seeing the card (4
variants tried: x, x censored, x5, gated); labels are another reading's peaks (Burst Octaves, 480 px crop, burst-relative).

## 5. Diagnostic frames (owner labels; acceptance check, camera AF box; `proto/2026-10-25-sg-diagcheck.py`)

| frame (owner) | z_f | shipped s, se | x s, se | x5 s |
|---|---|---|---|---|
| 0055 (Case 1, sharp) | file missing in `diag-2026-10`: not checked (a missing file is a FAIL) | | | |
| 0491 (sharp) | 31.5 | 0.40 pinned, 0.83 | 0.40 pinned, 1.35 | 0.40 |
| 0522 (focused, "kinda soft") | 17.9 | 0.49, 0.83 | 0.80, 1.18 | 0.40 |
| 0608 / 0609 (both sharp, 0609 sharper) | 44.6 / 48.4 | 0.40 / 0.40 pinned, 0.03 | 0.40 / 0.40 pinned | tie |
| 0805 (soft) | **2.1: gated out** | 1.37, 0.49 | 2.29, 0.36 | 2.05 |
| 1145 (sharp) | 8.5 | 1.87 | 1.62 | 1.62 |
| 1261 / 1262 (1262 sharper) | 102 / 66 | 2.47 / 1.75 | 2.57 / 1.83 | tie 0.40 |
| 1343 (sharp) | 18.5 | 1.16 | 1.22 | 1.14 |
| 1966 / 1969 (1969 sharp) | 270 / 478 | 1.05 / 0.92 | 1.20 / 1.07 | tie 0.40 |
| 2191 / 2193 (both sharp) | 165 / 14.3 | 0.95 / 1.25 | 1.14 / 1.45 | 0.40 / 0.70 |
| 0031 / 0032 (both sharp) | 11.3 / 7.1 | 1.45 / 0.97 | **2.07 / 1.75** | 2.07 / 1.44 |
| 0010 (sharp) | 865 | 0.40 pinned | 0.40 pinned | 0.40 |
| 0348 (sharp) | 39.9 | 1.25 | 1.61 | 1.61 |

The gate passes every owner-sharp frame and withholds only 0805. The pinned owner-sharp frames (0491, 0608, 0609, 0010) have large
z_f: a pinned reading with fine structure present is a real "sharper than the table" bound, a pinned reading without it is the
artefact; the gate tells them apart where the se cannot. Variant x keeps the in-burst orders 1262 > 1261 and 1969 > 1966, but
widens 0031 / 0032 by +0.51 / +0.85 log2 px (Case 8 level risk) and x5 ties 0608 / 0609, 1261 / 1262, 1966 / 1969 (Cases 2, 4, 6
cannot be decided by x5).

## 6. What the pair-set test needs (not run)

- Inputs per judged crop / AF box of H, C, P (`analysis-scripts/pairval/validate.py`, recomputed from the RAWs at the commit under
  test): z_f (exists as `tdf`), EW shipped, EW x, EW x5 (needs the R/B-mask variant in the analysis pass or a validate hook), the
  pinned flag.
- Arms, each paired against the Fusion Score on the same pairs, per set and ISO band, scene bootstrap, plus the Order Stability
  table (all pairs, top-5) and diagnostic cases 1-9: (A) gate only (EW and the lum_z2 fill withheld when z_f < 3; merged27's x_E >= 0.70
  proof path requires z_f >= 3); (B) A + EW x; (C) A + EW x5. Pre-register before running.
- Kill: any set or band with a paired 95 % CI entirely below 0; any top-5 flip increase without a matching gain; any diagnostic
  case failing (Case 1 needs its file); in-focus loss: more than 5 % of the u_geo stack sharp frames (5bw, 68 frames) losing the
  EW reading under the gate.
- Predicted: wins on blank or featureless boxes and deep defocus (false S 100 removed; the merged27 x_E >= 0.70 path), and on
  stacks at ISO >= 6400; losses on small high-ISO eye boxes whose fine band sits near z_f 3 (0032 at 7.1), on coloured content
  where R or B has no contrast (variant x has no core), and for x5 on thin lines (blurred line read as a step) and sharp-end order.

## 7. Verified vs not

- Checked numerically: the replay equals the stored C++ readings (44 stacks); z_f null; RAW Detail null SD ~2; the selection excess
  on core px (stack 25); detection on R / B removes the pin and the U (card, 880 frames); synthetic low-contrast defocus reads 1.7-2.5
  px with the shipped mask.
- Derived only: the regression-slope argument for the bias (2.97 / 0.16); the p-collapse explanation (observed on stack 25, not
  derived generally).
- Inferred, not shown: the G x RB offset comes from noise shared by adjacent pixels (crosstalk or readout); a dark-strip or flat
  test would settle it.
- Not tested: colour targets for the R / B mask; pair sets; the C++ cost (numpy recompute: ~1 s per 980 x 940 px box, 20 frames per
  stack in 15-20 s on 4 cores, decode included).
