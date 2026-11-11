# Spectral Cutoff in level v3: the two-limit form, and why the content term hurts the high-ISO order (eagle, 2026-11-11)

Brief: magpie 2026-11-11 (MODEL_V only; readings, CACHE_V, GATE_V unchanged), and magpie's three corrections the same day. Prototype:
`notes/eagle/proto/2026-11-11-cutoff-two-limit.py`. Levelcheck adapter: `analysis-scripts/levelcheck/cand_cutoff2.py` (CUTOFF2_FORM =
ship, TL4, nocontent, G06). Scripts and outputs: `<magpie-data>/eagle-cutoff2/` (a_rows ... n_kappa, *.txt). Labels: the owner's pair
picks (HUMAN); u_geo of the focus geometry (human-derived focus positions, kd 0.6); Burst Octaves reference (owner-endorsed 2026-11-11),
not a per-frame owner rating; eye / N grades and diag verdicts (HUMAN, acceptance only).

## 1. Verdict

- TL4, the two-limit form: **killed**. K1 fails: on H, S is -0.1 [-1.7, +1.6] and u is -0.6; at H 12800 the CI is [-3.2, -0.3]. K2 fails: the eye rule fails (owner-sharp R52_1018 reads Very soft), and the Case 2 order is a tie. K3 passes (LOSO nll 0.679 vs CUT2 0.974).
- Content off (CUT1 as u2): information only. K1 passes (H S +2.9 [+0.5, +5.5], u +4.5). K2 fails (eye 19/26, R52_1018 Very soft, Case 2 order tie). K3 fails (LOSO 1.018 > 0.974).
- G06, the content term only where the frame's own cutoff is >= 0.06 c/px: a preview, designed after the above, threshold derived not swept.
  - K1 passes: all pairs S +2.0 [+0.4, +3.8], H +2.5 [+0.4, +5.0], u on H +3.7 [+1.3, +6.1], no CI below 0 anywhere.
  - Top-5 has 1 flip (+1/-0).
  - K2 fails on exactly one frame, the owner-sharp eye R52_1018 (Probably sharp 46.6 -> Very soft 8.1). Diag 2-7 and 9 PASS.
- Root cause, beyond magpie's diagnosis: c_zc is not exogenous to blur. Physics (disc MTF over the coarse band) predicts it falls by 0.09 log10 per log2 px at u 3-6.5; the u_geo stacks show 0.13. Any content credit therefore rewards the blurrier frame of a deep-blur pair.
- A one-shot (raw_cut, c_zc) pair cannot tell "low content because the target is plain" (R52_1018) from "low content because the blur removed it" (H far frames).
- My recommendation for one more round is the joint model p(x, c | u), with the content loss κ(u) taken from the disc MTF (not fitted). The Box Edges reading then decides between the two explanations (section 7). No round past this one without magpie's go.

## 2. magpie's diagnosis checked (step 1; b_diag.py)

Readings recomputed through `levelv3` of the worktree (main 519f6da): u1/u2 parity with the dump is 0 of 869 frames differing.
- u2g0 (CUT2 with g = 0) is within -0.1 of u1, so the whole u1 -> u2 loss is the content term. Confirmed.
- u2 - u1 agreement:
  - all -4.9 [-6.8, -2.8] (burst)
  - H -6.1 [-8.5, -3.7] (burst), [-8.6, -3.3] (scene)
  - C -0.9 [-2.2, +0.4]
  - P -2.1 [-6.8, 0]
- H strata by Burst Octaves rank: both near -5.1 [-9.1, -1.5]; both far -8.9 [-13.2, -4.3].
- Of the 120 H flips, 26 go right and 94 go wrong. All 94 wrong ones promote the lower-c_zc frame, none involve a pin, and the median min u1 is 4.44 log2 px.
- Within-burst Spearman(c_zc, Burst Octaves score) is H +0.87, C +0.26, P +0.66 (bl_rel is a score: higher = sharper).
- I found nothing wrong in the pilot.

Mechanism pair: H2, ISO 12800 (`R52_6298+30|1372,3256,480`). The owner picks R52_6312 over R52_6323.

| Frame | raw_cut (c/px) | c_zc | Burst Octaves score | u1 | u2 | u TL4 |
|---|---|---|---|---|---|---|
| R52_6312 | 0.034 | 2.11 | 0.13 | 5.82 | 5.37 | 5.51 |
| R52_6323 | 0.025 | 1.75 | -8.43 | 6.31 | 4.86 | 3.52 |

The blurrier frame lost coarse content. Its lower cutoff is then "explained" by low content and credited, and TL4 credits it harder (x_snr(1.75) = 5.0 covers its x of 5.35).

## 3. Content references (correction 2; e_content_ref.py)

Within-stack OLS slope on u_t (log10 per log2 px; all / u >= 3 / u < 2), then the median within-burst Spearman with the Burst Octaves score (H, C, P):

| Reference | Slope all | Slope u >= 3 | Slope u < 2 | H | C | P |
|---|---|---|---|---|---|---|
| c_zc, bins 0-4 (shipped) | -0.066 | -0.133 | -0.010 | +0.87 | +0.26 | +0.66 |
| c_lo, bins 0-1 | -0.032 | -0.078 | -0.003 | +0.64 | +0.14 | +0.43 |
| c_24, bins 2-4 | -0.183 | -0.368 | -0.029 | +0.98 | +0.57 | +0.77 |
| c_cut4, bins 2 to f_cut/4 | -0.187 | -0.319 | -0.047 | +0.97 | +0.77 | +0.90 |

- Dropping bins 0-1, or tying the band to the frame's own cutoff, makes the reference *more* blur-dependent, not less.
- Bins 0-1 are the least affected, but at windows < 480 px bin 0 is DC/detrend-dominated.
- Ln is exogenous inside a burst (sd 0.005 log2).
- The noise-SD-normalised power ratio (correction 1) cannot be separated from the stored sums: V mixes |s|^2 σ^2 and σ^4. Not computed.

Physics check (n_kappa.py, derived and computed; no fit):
- Model: uniform disc of diameter D = 2^u, f^-2 scene power times annulus size, z proportional to band power.
- Predicted fall of c_zc: 0.001 log10 over u 0-2, mean slope -0.088 per log2 px over u 3-6.5, -0.15 at u 6.
- Observed: -0.010 and -0.133. Same regime and same order; the observed slope is about 1.5x steeper (real PSF is not a disc; detrend/window effects). Inferred, not tested.
- Disc MTF at the coarse band top (0.03 c/px): 0.93 at D 8, 0.74 at D 16, 0.52 at D 23, 0.22 at D 32. First zero at 1.22/D.
- So no band of the stored 40-bin spectrum is blur-immune for u >= 5 (D >= 32 px puts the first zero below 0.04 c/px).

Correction 1 is accepted as stated: z is amplitude SNR where signal >> noise and power SNR near the cutoff, so g -1.91 maps to γ ≈ 4. I left g_s unconstrained.

## 4. Forms and fits (step 3; d_fit.py, f_boot.py)

Fit set: 447 u_geo rows (the CUT2 set), 13 scenes. Support: u [0.21, 6.81], c_zc [1.254, 3.243], Ln [-2.08, 2.64]. 73 rows sit at the Nyquist pin (censored), 6 at the floor. The deep rows (u >= 3) are nearly all H at Ln ≈ 2, so u and Ln are confounded.

Tobit nll per row:

| Form | In-sample | LOSO | LOSO u<2 | LOSO u>=3 | Within-stack concordance, abs(du) >= 0.5 (n 2824) | Same, u>=3 pairs (n 1453) |
|---|---|---|---|---|---|---|
| CUT1 (no content) | 0.762 | 1.018 | 0.644 | 1.208 | 0.953 | 0.938 |
| CUT2 (shipped) | 0.604 | 0.974 | 0.694 | 1.090 | 0.906 | 0.852 |
| TL, p free | 0.476 | 0.858 | 0.560 | 0.965 | 0.904 | 0.846 |
| TL4 (p = 4) | 0.541 | **0.679** | 0.549 | 0.705 | 0.880 | 0.809 |
| TL8 / TL16 | 0.570 / 0.581 | 0.798 / 0.836 | | | 0.896 / 0.900 | |
| TLlo (c from bins 0-1) | 0.575 | 0.919 | | | 0.927 | 0.891 |
| TLn (noise-only SNR limit) | 0.729 | 1.539 | | | 0.960 | 0.939 |

TL4 constants with scene-bootstrap 95 % CIs (200 reps):

| Constant | Value | 95 % CI |
|---|---|---|
| a_s | 2.161 | [1.508, 2.415] |
| g_s | -3.755 | [-4.916, -2.487] |
| a_b | 1.097 | [0.495, 1.584] |
| b_b | 0.671 | [0.512, 0.785] |
| s0 | 0.416 | [0.338, 0.491] |
| s1 | 0.000 | [0, 0.124] |

CUT2 refit: a 2.184 [1.787, 2.385], b 0.347 [0.245, 0.507], g -1.913 [-2.479, -0.938].

LOSO inversion, median abs(u_hat - u_t), cut-only: TL4 0.56, CUT1 0.58, CUT2 0.70. CUT2 is biased +0.70 at u 3-4.5; TL4 is -0.01 there and -0.39 at u > 4.5.

Forking path: p = 4 was fixed after the free-p fits were unstable per fold (free p LOSO 0.858). Say so with the number.

**Why the better nll is the wrong criterion here.** p(x | u, c) on u_geo rows rewards a form for using c as a blur proxy, because c carries blur information inside a stack. Every content form gains LOSO nll and *loses* within-stack order against CUT1 (TL4 0.880 vs 0.953). Near focus, CUT2's LOSO (0.694) is worse than CUT1's (0.644): its whole u_geo gain is in the deep-blur rows, where c is a proxy. For c-dependent forms, the forward nll cannot be the deciding criterion; the inversion order is.

TL4 shape (proto `_selftest`):
- Content weight w(u) at c 2.5: 0.98, 0.75, 0.32, 0.07 at u -0.5, 1, 2, 3.
- At c 2.0, w stays 0.93 up to u 3 and 0.67 at u 4: the crossing u* = 4.38. At c 1.5, u* = 7.2.
- So the fade happens where c is high, but on low-c frames, exactly the H far frames, the credit stays on.

## 5. Evaluation (step 4)

### 5.1 Rank (owner pairs, HUMAN; g_rank.py, l_gate.py; recomputed from the dump, S parity 0/869 with v3_S and with s_crop)

S agreement:

| Stratum | n | ship | TL4 | nocont | G06 |
|---|---|---|---|---|---|
| all | 1478 | 77.2 | 77.4 | 79.7 | 79.3 |
| H | 1108 | 74.4 | 74.3 | 77.3 | 76.9 |
| C | 323 | 85.6 | 86.4 | 86.5 | 85.9 |
| P | 47 | 86.2 | 88.3 | 88.3 | 88.3 |
| H 6400 | 270 | 74.4 | 78.1 | 80.7 | 78.5 |
| H 12800 | 305 | 81.8 | 80.2 | 83.1 | 83.4 |
| H 25600 | 337 | 78.9 | 77.2 | 82.8 | 82.5 |
| H 51200 | 196 | 55.1 | 55.1 | 54.1 | 55.1 |

Paired against ship, S, burst CI:

| Set or band | TL4 | nocont | G06 |
|---|---|---|---|
| H | -0.1 [-1.7, +1.6] | +2.9 [+0.5, +5.5] | +2.5 [+0.4, +5.0] |
| H 12800 | **-1.6 [-3.2, -0.3]** | +1.3 [-1.1, +3.4] | +1.6 [-0.7, +4.3] |
| <1600 | +2.8 [0.0, +5.6] | +2.8 [-0.4, +6.0] | +0.8 [0, +2.4] |
| 1600-5000 | +0.6 [-2.3, +3.2] | -0.6 [-2.0, 0.0] | 0.0 |

Paired against ship, u, H: TL4 -0.6 [-2.6, +1.4]; nocont +4.5 [+2.0, +7.1]; G06 +3.7 [+1.3, +6.1]. Scene CIs are similar (g_rank.txt, l_gate.txt).

Ground Truth Fusion Order Stability (1478 owner pairs H/C/P; baseline = ship recomputed at main 519f6da; top-5 = both frames in ship's top 5 of the burst by S, 324 pairs):

| Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| ship (merged38) | 1141.5/1478 (77.23%) | 0 (0.00%) | 272.5/324 (84.10%) | 0 (0.00%) |
| TL4 | 1144.0/1478 (77.40%) | 66 (4.47%) (+35, -31) | 271.0/324 (83.64%) | 14 (4.32%) |
| TL4, lower bound u_floor | 1145.5/1478 (77.50%) | 76 (5.14%) (+40, -36) | 270.5/324 (83.49%) | 28 (8.64%) |
| content off | 1177.5/1478 (79.67%) | 101 (6.83%) (+69, -32) | 269.5/324 (83.18%) | 20 (6.17%) |
| G06 (preview) | 1171.5/1478 (79.26%) | 66 (4.47%) (+48, -18) | 273.5/324 (84.41%) | 1 (0.31%) (+1, -0) |

### 5.2 Level checks (acceptance only; cand_cutoff2.py, lv_*.md)

Not checked:
- Card: 16/16 files missing, because the offload drive is not mounted and MAGPIE_OFFLOAD is unset. The levelcheck run crashed in eval_card (empty bootstrap); I re-ran eye/diag/n from the stored scores.
- N: 65 of 199 files missing.

| Check | ship | TL4 | content off | G06 |
|---|---|---|---|---|
| Eye within one level | 21/26 PASS | 20/26 FAIL | 19/26 FAIL | 20/26 FAIL |
| Owner-sharp eye at Very soft | 0 | 1 (R52_1018) | 1 (R52_1018) | 1 (R52_1018) |
| Eye AUC | 0.809 | 0.779 | 0.779 | 0.785 |
| Case 2 order (0608 < 0609) | 99 < 100 PASS | 99 = 99 FAIL | 99 = 99 FAIL | PASS |
| Case 3 (0805) | 20 | 15 | 7 | 20 |
| Case 4 (1261 / 1262) | 93 / 100 | 58 / 81 | 35 / 47 | 93 / 100 |
| Cases 5-7 and 9 | PASS | PASS | PASS | PASS |
| Case 8 (known fail) | FAIL | FAIL | FAIL | FAIL |
| N within one level (134 present) | 132 | 132 | 132 | 132 |
| N AUC | 0.771 | 0.849 | 0.815 | 0.771 |
| N graded pairs | 77.8 % | 84.2 % | 81.0 % | 77.8 % |

- TL4 and content off lower many in-focus low-ISO N and eye frames by 5-45 S (e.g. N R52_1328: 100 -> 45 under TL4).
- G06 moves only R52_1018 among all level-check frames.
- R52_1018 (owner sharp; read_frame from the RAW): raw_cut 0.0556 c/px, c_zc 1.48, fa_tile75 0.191, Ln 0.87, blur-evidenced, no ue. u1 3.81; the content term reads it 1.11 (S 46.6). It is the confound in one frame: a low cutoff from low content on a plain target. Moving F_GATE below 0.0556 would pass it. That is a constant set to a named frame, so I did not do it.

### 5.3 Burst Octaves reference (owner-endorsed 2026-11-11), not a per-frame owner rating (j_bo.py)

Setup:
- 31 static bursts: C1, C2, C4-C11, H1-H3. Skipped: ISO < 800, the KNOWLEDGE 00.4 double-peak stacks, all of H4-H6.
- Peak = highest Burst Octaves score. Far = 4+ frames from it in file order. Sharp = S >= 74.

| Stop | Frames | Median S, ship / TL4 / nocont | Sharp, ship / TL4 / nocont |
|---|---|---|---|
| H 6400-51200, peaks | 8 | 37-60 / 32-59 / 28-64 | 0/8 everywhere |
| C1600-5000, peaks | 12 | 91.6 / 90.1 / 90.3 | 10 / 9 / 9 |
| C>=6400, peaks | 7 | 100 / 94.1 / 99.3 | 7 / 7 / 7 |
| C<1600, peaks | 4 | | 4/4 everywhere |
| Far frames, all configurations | 265 (61 unrated at 51200) | | 0 (round 1 said "ship has one at H 51200": wrong, see 9.6) |

The H peaks never reach Sharp in any configuration; their limit lies elsewhere (noise ceiling BETA·Ln and the H peaks' own blur). This needs its own question. G06 was not run here.

### 5.4 Ladders (agent labels): NOT RUN

The kills had already fired on K1/K2, and I did not locate the merged36/38 ladder rescore inputs within this run. It is open for G06 if magpie takes it further.

## 6. Hidden prior (correction 3)

- Lowering the grid start to -1.0 changes the u of 666 frames, but the S of only 77 by more than 1. It costs C: S -1.5 [-3.2, -0.3].
- A lower bound at u_floor(airy) costs C/low ISO on u: -2.2 [-4.0, -0.8]. On S, top-5 has 20 flips.
- Both directions lose against -0.5, and TL4 with the u_floor bound is no better than TL4 with the grid.
- So -0.5 does work as a prior. **Keep U_GRID from -0.5 and document it as a stated prior**: about 0.6 log2 px below the D_PIX floor 0.9 px (-0.15). Do not move it inside this change.
- The cleaner long-term form is a proper prior on u (e.g. the u_geo label distribution) rather than a grid edge. Untested.

## 7. One more round: what I would try, and the kill rules I would set first

1. Joint model p(x, c | u):
   - Observation model: c = c0 - κ(u), with κ(u) from the disc MTF over bins 0-4 (n_kappa.py, no fit; optionally one scale factor fitted on u_geo, CI reported).
   - c0 ~ N(μ_c, σ_c) is the population of in-focus content (u_geo rows with u < 2: c_zc support [1.25, 3.24]).
   - x | u, c0 follows the shipped CUT2 line, with c0 in place of c_zc.
   - The level integrates c0 out: low c is then partly evidence of blur, and the Box Edges reading decides.
   - Prediction:
     - R52_1018 keeps its credit: BE 0.191 says near focus, so low c is read as plain content.
     - The H far frames lose theirs: no BE, cutoff low, so low c is read as blur.
   - Kill rules: K1-K3 as here, plus R52_1018 not Very soft without any constant set to it.
2. G06 as is: it fails K2 on R52_1018. Do not ship it. It is the floor the joint model has to beat on rank (H +2.5 S, 1 top-5 flip).
3. CZC_PIN 0.5 and RD_CZC 1.25: unchanged by this run. The fit support minimum c_zc is still 1.254 on the 447 rows, and no form here moves that support. Under the joint model, the PIN guard would become redundant: c far below the c0 prior is blur evidence, so it needs no hard drop. Re-derive it then, not now.

## 8. What is derived, checked, cited, guessed

- Checked numerically:
  - u parity (0/869)
  - All fits, CIs and LOSO
  - Rank tables
  - Disc MTF numbers and κ(u)
  - TL4 envelope and weights (proto _selftest)
- Derived only: the joint-model prediction for R52_1018 and the H far frames.
- Guessed: why the observed c_zc slope is about 1.5x the disc prediction.
- Not verified:
  - Card rule and 65 N frames (files offline)
  - Ladders
  - G06 on the Burst Octaves reference

## 9. Round 2: the joint model p(x, c | u) (JM)

Scripts in `<magpie-data>/eagle-cutoff2/`: o_joint.py (fit, LOSO, K3), p_joint_rank.py (K1), cand_cutoff2.py with CUTOFF2_FORM=JM (K2,
lv_JM.md), j_bo.py (K4, j_bo2.txt), q_hpeaks.py (H peaks), r_parity.py. Prototype: form 'JM' in `proto/2026-11-11-cutoff-two-limit.py`
(CUT_JM, kappa, joint_loglik, make_joint).

### 9.1 Model and units

- x = -log2 raw_cut (raw_cut in cycles per sensor px), censored at the Nyquist pin x <= 2. c = c_zc (log10 z, bins 0-4, f < 0.03 c/px).
  u in log2 sensor px (equal-disc diameter), Ln = log2(sn_ref / 2.1004).
- c = c0 - kappa(u) + e_c, e_c ~ N(0, s_c). Prior c0 ~ N(m0 + beta·Ln, sig0), fitted on the in-focus u_geo rows only (u_t < 2, n 146).
- x | u, c0 ~ N(mu, sd), mu = smax_4(x_snr(c0), x_blur(u)), x_snr = a_s + g_s (c0 - 2.5), x_blur = a_b + b_b u, sd = s0 + s1 u.
- Level: p(x, c | u) = N(c; m0 + beta Ln - kappa(u), sqrt(sig0² + s_c²)) · E[p(x | u, c0) | c, u], the expectation over the c0
  posterior (mean (a(c + kappa) + b prior)/(a + b), variance ab/(a + b), a = sig0², b = s_c²) by 24-node Gauss-Hermite.
- Box Edges stays its own line; floor term and RD as shipped. U_GRID from -0.5 kept and stated as a prior (section 6).
- Every constant fitted on the 447 u_geo rows (agent physical labels); nothing set or swept on pairs, eyes, diag, N or Burst Octaves.

### 9.2 kappa(u) from the disc MTF (no fit)

- D-to-u: u = log2 D (equal-disc diameter, sensor px). Disc LSF sd = D/4, checked numerically: 1.0000 / 4.0000 / 16.0000 at D 4 / 16 / 64.
- kappa(u) = -0.5 log10 sum_k w_k MTF_disc(f_k; D)² (amplitude regime: half the log10 power loss), w = measured in-focus power profile
  over bins 0-4 [0.336, 0.294, 0.185, 0.112, 0.082].
- kappa: 0.000 / 0.002 / 0.006 / 0.025 / 0.081 / 0.188 / 0.326 log10 at u 1-7 (f^-1 weights give smaller values: 0.117 at u 6).
- Mean physics slope over u 3-6.5: -0.071 log10 per log2 px. Observed within-stack: -0.133. Ratio 1.9x. **Kept the physics value; did
  not fit kappa to close the gap** (as briefed). The gap stays unexplained (guess: z = ΣS/√ΣV behaves partly as a structure count, not an
  amplitude; the 1.5x of round 1 used another weighting).
- beta of c on Ln within scene: -0.062, against -0.301 if c were an amplitude SNR. c_zc is nearly noise-free.

### 9.3 Fit (all 447 rows) and K3

- Content: m0 2.637, beta -0.062, sig0 0.248, s_c 0.053 (n 146).
- x: a_s 2.188, g_s -3.890, a_b 1.053, b_b 0.689, s0 0.417, s1 0.000. In-sample nll/row 0.554.
- LOSO folds stable except H2 (beta -0.038, sig0 0.190, g_s -3.09).
- **K3 within-stack concordance (LOSO) 0.948 (n 2824) vs threshold 0.933 (CUT1 0.953 - 0.02): PASS.** u >= 3: 0.931 (n 1453); u < 2: 0.798
  (n 129). Without the c marginal 0.869 (u >= 3: 0.816): the marginal is what restores the order.
- **K3 LOSO inversion median |u_hat - u_t| 0.523 vs <= 0.70: PASS.** By u_t band (bias / median |e|): [-1,1) +0.16/0.29 (n 89); [1,2)
  -0.18/0.81 (57); [2,3) -0.15/0.66 (74); [3,4.5) +0.22/0.60 (98); [4.5,8) +0.10/0.47 (129).
- LOSO forward nll/row 0.728 (reported, not a criterion).
- Proto parity with o_joint.py on all 447 rows: posterior median |du| median 1.8e-6, max 1.2e-5 log2 px; the 3.6e-2 log-lik gap sits at
  relative log-lik -15 (tails only).

### 9.4 K1 rank (owner pairs, HUMAN; S as shown, ties and unrated 0.5; recomputed from the dump through level_of)

| Stratum | ship | G06 | JM | JM - ship [burst CI] [scene CI] |
|---|---|---|---|---|
| all | 77.2 | 79.3 | 79.4 | +2.1 [+0.3, +4.1] [+0.1, +4.3] |
| H | | | | +2.5 [+0.2, +5.2] [-0.2, +5.1] |
| C | | | | +0.5 [-1.2, +2.3] |
| P | | | | +4.3 [0, +10.0] |
| < 1600 / 1600-5000 / >= 6400 | | | | +2.8 [0, +5.6] / +0.6 [-1.4, +3.0] / +2.3 [0, +4.6] |
| H 6400 / 12800 / 25600 / 51200 | | | | +5.6 [+0.4, +10.3] / -0.3 [-2.9, +3.1] / +4.2 [-1.5, +9.5] / 0 |

- JM - G06 all: +0.1 [-0.8, +1.0]. On u (not S), JM - ship H +3.0 [+0.4, +5.7]; JM - G06 at H 51200 -4.1 [-7.2, -1.4].
- JM changes the S of 577 frames vs ship.

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| ship (v3 S) | 1141.5/1478 (77.23%) | 0 (0.00%) | 272.5/324 (84.10%) | 0 (0.00%) |
| G06 | 1171.5/1478 (79.26%) | 66 (4.47%) (+48, -18) | 273.5/324 (84.41%) | 1 (0.31%) (+1, -0) |
| JM | 1173.0/1478 (79.36%) | 91 (6.16%) (+62, -29) | 272.0/324 (83.95%) | 13 (4.01%) (+7, -6) |

**K1: PASS** on all four conditions: no stratum with a CI entirely below 0; H burst CI above 0 (+0.2); all-pairs not below G06; top-5
worse 6 <= better 7.

### 9.5 K2 level (acceptance only; lv_JM.md)

- Eye rule 20/26: FAIL. R52_1018 Very soft, S 16.0 (ship 46.6, G06 8.1). Eye AUC 0.779.
- Diag: Case 2 order a 99/99 tie: FAIL (strict order). Case 3 S 14 PASS. Case 4 1261 57 / 1262 81 PASS. Cases 5, 6, 7, 9 PASS. Case 8
  FAIL (known, as ship).
- N: 132/134 within one level, as ship (65 frames offline). N AUC 0.849; graded pairs 84.2%.
- Card rule: NOT RUN (offload SSD not mounted).
- Level moves vs ship: eye R52_1018 likely -> vsoft, R52_0964 sharp -> likely; diag R52_1261 sharp -> likely, R52_1145 sharp -> soft; N
  R52_0958, 1086, 1927, 0337, 1328 sharp -> likely, R52_0969, 0979 likely -> soft.
- Eye S (ship / TL4 / G06 / JM): 0237 11.1/8.8/11.1/7.8; 0272 71.0/47.8/71.0/47.6; 0566 100/84.5/100/84.4; 0964 75.5/68.4/75.5/68.0;
  1018 46.6/26.6/8.1/16.0; 1777 38.3/28/38.3/28.
- **K2: FAIL.** Mechanism (checked on the eye rows): the coarse-band content does not predict the fine-band SNR. Eye boxes have low c but
  fine lashes (R52_0566: c 1.97, x_snr(c) about 4.25, observed x 2.03), so x_snr(c) is contradicted there and any two-limit form reads
  near-focus frames blurrier than CUT2, whose eye "credit" is itself a low-c extrapolation that drives u below the grid (S 100). JM
  reproduces TL4's near-focus softening; the 9.1 prediction (BE rescues R52_1018) was wrong: BE 0.191 does not outweigh the cut + c term.

### 9.6 K4 Burst Octaves reference (owner-endorsed 2026-11-11, not a per-frame owner rating; j_bo2.txt, 31 bursts)

| | Far frames Sharp | C peaks Sharp | H peaks Sharp |
|---|---|---|---|
| ship | 0/199 | 21/23 | 0/8 |
| G06 | 0/199 | 21/23 | 0/8 |
| JM | 0/199 | 20/23 | 0/8 |

**K4: PASS** (far not above ship; C peaks 20 >= 20). Correction to round 1: ship's far-Sharp count is 0, not 1. Round 1's j_bo.py
picked the peak by argmin of bl_rel, which is a higher-is-sharper score; fixed to argmax. The K4 threshold "ship's 1" therefore reads
"ship's 0", and JM meets it.

### 9.7 Ladders (agent labels): NOT RUN (K2 fired; precondition K1-K4 all pass).

### 9.8 Stop rule

K2 fired. Per the brief, no third form. The choice is magpie's: ship nothing, or take G06 to the owner with its cost stated (R52_1018
owner-sharp eye reads Very soft, S 8.1; everything else in K1/K2/K4 passes).

### 9.9 Diagnosis: the H peaks read 0/8 Sharp (q_hpeaks.py)

All eight: airy 1.219 px, u_floor 0.21. u_t from the u_geo labels (agent physical labels). x_snr(c0) at the JM u.

| Frame | Scene ISO | Ln | raw_cut | c_zc | u BE / u cut ship->JM / ue | u ship -> JM (set by) | u_lim | S ship -> JM | x | x_snr(c0) | u_t (stack min?) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R52_6276 | H2 6400 | +0.90 | 0.1786 | 2.47 | 2.32 / 0.95->1.22 / 2.03 | 1.59 -> 1.83 (BE+cut) | 0.16 | 37.1 -> 31.3 | 2.49 | 2.27 | 1.97 (no, 1.77) |
| R52_6203 | H1 12800 | +1.38 | 0.2041 | 2.52 | 1.21 / 0.79->1.05 / 1.25 | 0.87 -> 1.08 (BE+cut) | 0.22 | 63.7 -> 55.0 | 2.29 | 2.09 | 0.86 (yes) |
| R52_6306 | H2 12800 | +1.43 | 0.1440 | 2.37 | 1.87 / 1.20->1.41 / 2.00 | 1.49 -> 1.72 (BE+cut) | 0.22 | 41.4 -> 35.4 | 2.80 | 2.67 | 0.68 (yes) |
| R52_6221 | H1 25600 | +1.94 | 0.1636 | 2.36 | 1.38 / 0.83->1.16 / 1.12 | 0.98 -> 1.12 (JM: EW bound) | 0.28 | 61.7 -> 56.2 | 2.61 | 2.72 | 0.39 (yes) |
| R52_6342 | H2 25600 | +2.02 | 0.1368 | 2.07 | 2.15 / 0.43->1.50 / 1.98 | 1.10 -> 1.94 (BE+cut) | 0.29 | 57.4 -> 31.9 | 2.87 | 3.78 | 1.77 (no, 1.59) |
| R52_6249 | H1 51200 | +2.57 | 0.1212 | 2.18 | 1.48 / 1.06->1.48 / 1.11 | 1.11 (EW bound, both) | 0.36 | 59.3 | 3.04 | 3.37 | 0.22 (yes) |
| R52_6367 | H2 51200 | +2.63 | 0.0834 | 1.93 | - / 1.18->2.26 / 1.90 | 1.18 (cut only) -> 1.90 (EW bound) | 0.37 | 56.8 -> 34.6 | 3.58 | 4.30 | 0.22 (yes) |
| R52_6487 | H3 51200 | +2.64 | 0.1212 | 2.12 | 1.52 / 0.87->1.52 / 0.92 | 0.92 (EW bound, both) | 0.37 | 68.2 | 3.04 | 3.60 | 0.31 (yes) |

- Every peak's x is within about 0.2 of x_snr(c0) or below it: the cutoff sits at the SNR limit and carries little blur evidence.
- S >= 74 needs u <= u_lim + 0.43, i.e. u about 0.6-0.8.
- Two peaks (H2 6400, H2 25600) are not in focus by geometry (u_t 1.8-2.0; no frame of those stacks below 1.6): Soft is right there.
- Six are in focus by geometry (u_t 0.22-0.86), yet all three independent readings (BE, cutoff, Edge Width bound) read u 0.9-1.5,
  i.e. 0.5-1.2 log2 px above u_t.
- **One sentence:** for an in-focus ISO 6400-25600 frame to read Sharp, the limit has to change, not the cutoff: the cutoff is SNR-bound
  and BE and Edge Width agree on u 0.9-1.5 there, so either a noise de-biased edge reading removes about 0.5-1 log2 px of high-noise
  over-read, or u_lim's noise term (BETA·Ln = 0.12·Ln, 0.16-0.37 here) grows faster with Ln; under the owner's "noise sets the
  ceiling" rule the limit is the admissible lever, and which of the two is right is untested.

### 9.10 Derived, checked, guessed (round 2)

- Checked numerically: disc sd = D/4; kappa table; all fits and LOSO; K1 tables; K2 run; K4 counts; proto parity (all 447 rows); H-peak
  table and u_t lookup.
- Derived only: the JM marginal and c0 posterior (Gaussian algebra; the proto and o_joint.py agree numerically, which checks the code,
  not the algebra independently).
- Guessed: the cause of the 1.9x kappa gap; that the H in-focus over-read is noise bias in the edge readings rather than real blur
  (the u_geo labels are agent physical labels, not owner ratings).
- Not verified: card rule (offline), 65 N frames (offline), ladders, the Ln slope of an alternative limit.
