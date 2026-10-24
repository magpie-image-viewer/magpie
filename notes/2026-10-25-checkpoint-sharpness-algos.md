# Checkpoint 2026-10-25: sharpness algorithm inventory (jay)

Brief (magpie, from the owner 2026-10-25): "do a quick analysis of the currently present sharpness algos ... we're only fighting
with the weights, and not algos themselves ... Validate all the protocols, how they work, what data is fed into them, any
assumptions, fixed credits/penalties ... Highlight all of the weakspots, maybe we can retire some of the algorithms entirely".

Scope: main at **8a199e4** (merged27, track t33, pairscore ps12, GATE_V g21, CACHE_V c25), plus `../sharplib` and `../crxfast`
as checked out. The brief named f628812; main moved to 8a199e4 during the audit (merge fce69fa, merged27: one-shot fallback
level and feature parity). Everything below is re-checked against 8a199e4. Code first; docs only for the mismatch list.

Method: own windowed reads of `field/merged.py` (whole), `field/rawgate.py` (features, merged_inputs, parity_inputs,
score_frames), `field/diffraction.py`, `field/emptytarget.py`, `sharplib/src/model.cpp`; code-io READ jobs for `rawedge.py`,
`cppmodel.py`, sharplib tile kernels, `fastsharp.py` / `sharp.py`, `blurmeter.py`, `rawcrop.py` and the caller map (leads,
the load-bearing lines re-read). git log -S / blame for every constant's origin. Evidence from `notes/eagle/KNOWLEDGE.md`
5be-5bv and the notes they cite. No runtime run, no woodpecker run (nothing here needs a UI check).

Authorship convention used below: **G** = commit in the Gemini window 2026-10-21..23 (trailer `Google DeepMind Antigravity`, or
no trailer; the brief treats both as unreviewed hand tuning); **C** = Claude-authored with a fit or spec behind it.

## 1. The map: what reaches S, the level and the rank

```mermaid
flowchart TD
  subgraph inputs[Per-frame readings, one target ROI]
    JPG[embedded JPEG grey] --> MB[box_mb, box_es_dirs<br/>fastsharp/sharp.py]
    JPG --> LIB[lib_* box features]
    RAWG[RAW Box grey<br/>Box Shrink k1 + demosaic + Scoring Tone] --> RB[rb_* box features<br/>sharplib tiles]
    BAY[Bayer G1/G2 planes] --> EW[RAW Edge Width<br/>ew_s, ew_se, x_E, state]
    BAY --> TD[Empty Target raw_td<br/>-> Detail SNR tdf, tdm]
    BAY --> NZ[Frame Noise a,b<br/>-> sn_ref -> Ln]
    BAY --> CUT[Spectral Cutoff raw_cut]
    BAY --> LZ[RAW Detail lum_z2]
  end
  SW{JPEG Box Switch<br/>sn_ref < 1.70} -->|yes| LIB
  SW -->|no| RB
  LIB & RB --> BOX[fa_p, fa_tile75, es_n50]
  BOX --> BZ[_box_z: z, ramp, lum_z2 fill]
  LZ --> BZ
  CUT --> BZ
  EW --> BZ
  BZ --> SA[Stage A sum, 12 terms]
  TD --> SA
  NZ --> SA
  SA --> RANK[mg_rank = p_blur3 of burst u_hat<br/>ORDER ONLY]
  EW -->|in-focus edge| EP[edge path u_one = log2 max 0.9, airy, ew_s*2^-se]
  BZ -->|no in-focus edge| FB[fallback u_one = own Stage-B u_hat<br/>1.47 + 0.435 Ln - 0.348 z_t75 - 0.263 z_xE]
  EP & FB --> E[e = u_one - u_lim<br/>u_lim = log2 max 0.9, airy + BETA Ln]
  E --> S[S = 100 * 2^-max 0,e]
  MB --> CAP{caps: smear, over-noise, no-edge}
  S --> CAP --> LV[level from BANDS 74/45/28]
  NZ --> CAP
```

Three separate algorithms decide three separate things, and they do not share readings:

| Output | Decided by (8a199e4) | Readings that actually matter |
|---|---|---|
| In-burst **rank** (`mg_rank`, `af_viewer.py:4309`) | Stage A sum (burst centring is one constant per burst) | tdm, tdf, les (= ln es_n50), z_fa_tile75; z_fa_p small; z_x_E ~0 |
| **S and level**, frame with an in-focus edge reading | edge path, `merged.py:752-771` | ew_s, ew_se, airy, BETA x Ln only |
| **S and level**, frame without one | own Stage-B u_hat, `merged.py:693-696, 773` | z_fa_tile75, Ln (z_x_E only via the lum_z2 fill); z_fa_p, les, tdf, tdm weigh 0 |
| **Caps** at likely | `cap_why`, `merged.py:479-486` | box_mb + box_es_dirs (JPEG), blur_px, sn_ref, edge presence |

So a frame's rank and its level come from disjoint readings (rank: Detail SNR + steepness; level: edge sigma or a
tile75 regression). That is the root of "S says 100, rank says 4th" and of the ties: the owner is tuning two models that never
meet. (verified: code; the consequences are eagle's measurements, cited per row.)

## 2. Inventory, one row per algorithm

Columns: where it is computed, where it enters `merged.py`; input data; units and conversions; constants with origin; burst
dependence; evidence; verdict. "rank" = enters only mg_rank; "S-edge" / "S-fb" = enters S on the edge / fallback path.

### 2.1 Readings (producers)

**A1. Detail Contrast (`fa_p`)**
- Code: `cppmodel.raw_level` / `lib_level` -> `classify` (`field/cppmodel.py:123, 207, 227, 235`), coefficients
  `sharplib/src/model.cpp:87-91` (b0 -0.766, b_es 122.12 on es_c50, b_es2 -127.62 on es_n50, b_ob -0.819 on ob_q25,
  ob_missing -0.969). Enters `_box_z` (`merged.py:523-564`) as z_fa_p (MAIN mu 0.326 sd 0.252, `merged.py:255`).
- Input: RAW Box grey (rb_*) above sn_ref 1.70, embedded JPEG box (lib_*) below; ROI = AF box / user box / subject zone / pair
  crop (parity since merged27).
- Units: a probability from a logistic on two steepnesses (1/px); then z-scored. Diffraction Correction applied to the stored
  steepnesses (`diffraction.lib_row`).
- Constants: logistic fitted on the retired 854 graded set (fit, old labels). z weight in Stage A 0.118 / Lx -0.146
  (merged14 fit, C); Stage B weight 0.
- Burst: none.
- Evidence: hard AUC 0.815, floor 1.25 oct (worst of the box readings), N 0.742 (5bk). The two big opposite coefficients
  make it a difference es_c50 - es_n50 (a crude band ratio on 8-bit grey).
- Role today: rank only, small weight. **RETIRE** (smallest-gain term; its information is in fa_tile75 and es_n50, and a
  cleaner ratio exists in Band Ratio).

**A2. Tile Steepness (`fa_tile75` = es_q75, Diffraction-Corrected)**
- Code: sharplib `kernels_impl.inl:1475` (q75 of tile medians, tiles need >= 400 candidates and >= 40 selected px,
  local-range floor 40 grey `internal.h:95-97`); `diffraction.tile75` (`field/diffraction.py:216`, width_fix in quadrature,
  `:94-104`). Enters `_box_z` (`merged.py:541-545`): z (mu 0.204, sd 0.048), times (1 - 0.35 ramp).
- Input: RAW Box grey or JPEG box (switch). 
- Units: 1/px steepness; diffraction converts es -> Gaussian sd (`es_to_width`, prefilter var 0.25) and removes a Gaussian Airy
  sd 0.42 lambda N / pitch. Units consistent (sd with sd). 
- Constants: 40-grey floor (absolute grey, not noise-scaled: at ISO >= 6400 the selected "edges" are noise, 5bg); GAUSS_K 0.42
  (physics); S0_PX hypot(0.5, 0.29) (inferred OLPF).
- Burst: none.
- Evidence: best single level reading: hard AUC 0.891 (k1), floor 0.70 oct (smallest), N 0.853, but coverage 59 % (5bk); card
  offset (5bq). Rank weight 0.600 / Lx -0.292 (1415a70, see C1); Stage B -0.348 (merged14 fit).
- **KEEP** (the strongest one-shot level reading); SIMPLIFY its floor to a noise-scaled one.

**A3. Edge Spread (`les` = ln es_n50)**
- Code: sharplib `kernels_impl.inl:1410, 1479` (mean over grid offsets of the median fine-tile steepness); `rawgate.merged_inputs`
  (`rawgate.py:755-764`: rb_es_n50, else lib_es_n50; the JPEG's when the switch fires). Enters `_inputs` (`merged.py:571-573`).
- Units: ln(1/px), **no diffraction correction** (docstring `rawgate.py:737`), so f-number moves it.
- Constants: Stage A 3.344 / Lx -1.734 (merged14 fit, C). Stage B weight 0.
- Burst: none (rank only).
- Evidence: hard AUC 0.837 k1, 0.976 below ISO 6400, 0.684 at >= 6400; noise bias +0.26 per Ln (reads steeper with noise,
  5bk); Scoring Tone clip makes clipped edges read steep (5bu); JPEG box read gives es_n50 0.031 vs RAW 0.113 on R52_2706 (5bv).
- **KEEP** in the rank (largest clean steepness term below ISO 6400), only from the RAW Box (see B1), with Diffraction
  Correction like fa_tile75.

**A4. RAW Edge Width (`ew_s`, `ew_se`, `x_E`, state)**
- Code: `field/rawedge.py` (`read` -> sharplib `sharp_raw_mosaic_edge_width`, numpy reference `read_numpy :357-390`; x_E
  `:388`, jackknife `:319-333`), columns via `rawgate.edge_fields :139-150`. Read only when `edge_ok` (`rawgate.py:519-521`).
- Input: Bayer G1 x G2 gradient products on the analysis window (not the Box Shrink grey, not the Scoring Tone).
- Units: ew_s = **Gaussian-equivalent sd of the edge, sensor px**, from a step-calibration table S_GRID 0.4 .. 8.0 px
  (`rawedge.py:70, 296-300`: clipped at both table ends; the 0.40 "floor" is the table end, not a literal). ew_se = jackknife SE
  of **log2 s** (octaves), floor MIN_SE 0.03. x_E = minus the empirical-Bayes posterior mean of log2 s, prior MU0 0.365, TAU0 0.609
  fitted on the retired 854 set (`rawedge.py:53`).
- Constants: T_GRID 3..5, FDR 0.05, COS_MIN 0.87, MIN_CORE 20, MIN_BLOCKS 4, MAX_CORE_SHARE 0.5, SCALES 0.6/1.5/3.0 half px
  (5fa79ec, 2026-10-10, C, spike-calibrated). `edge_ok` contam >= 0.85 relaxation (e61adc4, **G**, untested; the framenoise
  own_ok rule is 0.97).
- Burst: none.
- Evidence: **cannot carry the level**: floor 1.28 oct, hard AUC 0.815, N 0.725, pinned at 0.40 on 24 of 96 owner-sharp N and
  18 of 411 D > 12 px stack frames ("the floor is no sharpness proof"); adds 0 in a joint model (5bf, 5bk). Best-edge width is
  blind to linear smear (card2: 380 frames pinned at 0.40 all Sharp, incl. heavy smear R52_0101 S 98, 5bn).
- **RETIRE as the level reading** (see C3); keep the state (edge / texture / none) as a content descriptor and Line-Width-type
  research input. x_E as a Stage A term is already dead weight (C1).

**A5. Detail SNR (`tdf`, `tdm`)**
- Code: `emptytarget.detail_snr` (`field/emptytarget.py:208-223`), via `rawgate.detail_snr_of :706-715`; enters `_inputs`
  (`merged.py:571`).
- Input: G1 x G2 cross-spectrum of the target window (Tukey), noise from the frame's noise line.
- Units: log10 of a detection SNR z = S / (kappa sigma^2 sqrt(nb) / N), floored at 0.3. **This is a signal magnitude, not a
  width**: it scales with contrast, exposure (signal over noise) and window size (sqrt nb).
- Constants: band edges 0.03 / 0.08 / 0.25 cy/px; Z_FLOOR 0.3 (merged14, C). Stage A tdf 2.425 / Lx -0.755, tdm 3.267 /
  Lx -0.075 (**1415a70**, Claude Sonnet, refit on focusdb + H + C + R: eagle 5be calls the gains in-sample / set-label oracle
  on focusdb verdict-expanded pairs).
- Burst: none in the reading; in the rank a missing value is imputed at the burst median (centring gives 0, `merged.py:600-608`).
- Evidence: best in-stack order, poor level (floor 1.35, 5bk); noise bias tdm -0.56 log10 per Ln, tdf -0.35 (5bk); size slope
  +0.20 / +0.14 log10 per doubling of side (5bk); content-SNR slope +0.65 / +0.85 per decade (5bm). On R52_2706 (owner-sharp,
  6.5 stops under) the Detail SNR alone is -6.2 logit: **an exposure / noise penalty inside the rank** (5bv). At ISO >= 6400
  it is the best rank reading (tdf AUC 0.859, 5bi).
- **SIMPLIFY**: replace the pair by Band Ratio (tdm - tdf, z_f >= 3), in which contrast, exposure and noise cancel (5bq: N
  0.831, pairs 83 %; caveat 5bt: on full dynamic bursts BR 61.5 % vs mg_rank 69.8 %; BIF BR 73.3 vs mg_rank 67.8 %). Needs the
  pre-registered pair table before it ships.

**A6. Exposure Noise (`sn_ref`, `Ln`)**
- Code: `rawgate.sn_ref_of :108` (SN_REF_K sqrt(a m + b) / m at m = SN_REF_FRAC x full), `merged.noise_term :509-514`
  (Ln = clip(log2(sn_ref / 2.100), -0.211, 2.089)).
- Units: 8-bit Scoring-Tone noise units at a fixed exposure; Ln in log2.
- Constants: SN_REF_FRAC 0.0826, SN_REF_K 30.33 (calibration medians, eagle 2026-10-18, C); s0 / lo / hi merged11 (fit).
- Where Ln enters: (a) every Stage A Lx_ interaction (rank); (b) **Stage B b_Ln 0.435 in the fallback S** (`merged.py:688`);
  (c) limit BETA 0.12 (`merged.py:617`); (d) over_noise cap (`merged.py:473-476`); (e) J5 choice (`which`, `merged.py:517`).
- **Break of the owner's noise rule on the fallback path**: e = u_hat_own - u_lim contains (0.435 - 0.12) Ln = +0.315 octave per
  Ln of blur charged for noise alone (up to +0.66 oct at Ln hi: S x 0.63). Owner: noise "should limit the max sharpness
  considered 100 %, not affect the score directly" (protocol audit section 5). On the edge path noise only enters the limit
  (lenient side), which is the allowed form.
- **KEEP** sn_ref as the noise input; **remove b_Ln from anything that sets S** (fallback u_hat); de-bias readings instead.

**A7. Spectral Cutoff (`raw_cut`)** — `cutofflib.read` (`rawgate.py:501-508`). Reaches the score only through the merged20
ramp (`merged.py:555-558`, when lum_z2 is missing). Evidence: best on the easy split (AUC 0.931), not near focus (0.803, 5bf,
5bk). **Score role: RETIRE** (with the ramp); keep the reading for research.

**A8. RAW Detail (`lum_z2_log10`)** — `rawfeat_cpp.lum_features` (`rawgate.py:491-495`). Officially weightless since merged12
(2026-10-18 lum study), but re-entered by **G** e61adc4 as (a) the z_x_E fill when x_E is missing: z = clip((z2 - 0.80) / 0.46,
-2, 3) (`merged.py:547-548`), which sets the fallback S through b_zx -0.263, and (b) the ramp term (`merged.py:552-554`).
Constants 0.80 / 0.46 / -2 / 3 hand-set. Evidence: floor 1.70 oct, the worst reading (5bk). **RETIRE** (missing x_E = median).

**A9. Box Anisotropy smear rule (`box_mb`, `box_es_dirs`)**
- Code: `fastsharp.measures` / `sharp.measures` (`field/sharp.py:105-118, 192-199`; FLOORS 25/40/60, top 10 %, per-bin min 15,
  directions only at floor 40) on the **embedded JPEG grey**, also on every ROI since t31 (`track.py:2025-2032`). Rule
  `merged.motion_smear :421-444`: box_mb >= 0.20 and min(box_es_dirs) < 0.135, or blur_px >= 30.
- Units: box_mb = 1 - min/max of per-orientation median steepness (dimensionless); 0.135 is an **absolute** steepness (1/px,
  contrast-normalised only through the local range), not scaled by pixel pitch, noise or the system limit.
- Constants: 0.20, 0.135, 30 px (2e491e8, **G**, hand-set).
- Burst: none (`burst.py:413-435` has a burst-relative mb_ex, not read by merged).
- Evidence: 27 of 40 owner motion rows left at Sharp, 10 of 360 non-motion Sharp capped (5bg); card2 fires on 34 %, of 32
  sampled Sharp->capped ~7 false (sharp eyes, long lid edges, 5bn); card3 fires 7 % quiet vs 9 % clear: blind to motion (5bo);
  0 of 8 motion rows at ISO >= 6400 seen (5bg).
- **SIMPLIFY -> replace** by Burst Smear when built (owner 2026-10-25 allows burst-relative smear; card3 8/8, false 1/14, 5bp);
  until then keep the box arm, drop the Blur Meter arm.

**A10. Blur Meter (`blur_px`)** — `field/blurmeter.py` (tile lag fit; LEVELS 15/30/60; V_MAX 30000 px/s exposure cap
`:440-449`; line guards coherence > 0.85 and lc <= 1.20 `:308-327`, f987a62 / 77ea12c **G**, tuned on Case 9). Cap arm
`blur_px >= 30` (`merged.py:440-442`). Evidence: +1 motion row for +115 false flags (5bg); at 1/1000 s the exposure cap equals
exactly 30 px and fires on every capped frame (5bo); defocused parallel lines give 214-288 px false lengths (5bo). Viewer default
off (`af_viewer.py:2111-2113`) but `blurmeter.ENABLED = True` in the module and the field CLI always rates
(`blurmeter.py:41`, `af_field.py:119-137`): **the same frame can be capped in `af_field` output and not in the viewer**.
**RETIRE from the cap** (keep as a display reading / Burst Smear fallback only at >= 40 px, never a capped value alone, per 5bp).

**A11. Empty Target** — `emptytarget.decide` (`emptytarget.py:187`, K_SD 3, C_MIN 0.010) in `rawgate.score_frames`
(`rawgate.py:938-943`). Unrates (no S), does not move S. 'noisy' is noise-driven unrating (consistent with "noise limits what
can be called"). Evidence: content gate, AUC 0.589 as a blur reading (5bk: not a blur reading, correctly not used as one).
**KEEP** as the gate it is.

### 2.2 Image preparation (changes the readings)

**B1. JPEG Box Switch** (`rawgate.jpeg_box :718-728`, `merged_inputs :759-763`, `_box_z :528, 539-540`): below sn_ref 1.70
(SN_JPEG_MAX, "equals ISO 1600 on the R5 Mark II", 7223abe, C) fa_p, fa_tile75 and es_n50 come from the embedded JPEG
(in-camera sharpening, NR and tone curve of one body's JPEG engine) and are z-scored with J5's mu/sd. Not sensor- or body-
invariant (the threshold is a body-specific noise level; the JPEG engine differs per body and picture style). Evidence: the
merged14 gain was +2.3 [-0.8, +5.5] on 262 pairs, CI touching 0 (merged.py docstring :61-62); R52_2706 BUG: underexposed
owner-sharp frame read on a 21-level JPEG, no edge tile, es_n50 0.031 vs RAW 0.113 (5bv, fix proposed in
`notes/eagle/2026-10-25-underexposure-2706.md`). **RETIRE** (RAW Box at every ISO; one scale, one path).

**B2. Box Shrink** (crxfast `crxfast_shrink_hf`, `rawcrop.SHRINK_K 1.0 :76`, `rawgate.shrink_plan :314-338`): per-coefficient
Wiener on the L0 bands, k = 1 at every ISO since ed54912 (the **G** attenuation law of e61adc4 is removed: previous finding
fixed). Feeds only rb_*. Evidence: k law measured as a noise credit and reverted; k 1 kept (5bi). **KEEP.**

**B3. Scoring Tone** (`rawcrop.tone_m :738`, TONE_MID 0.18, 971db56, C): gain to median 0.18, sRGB gamma, uint8 clip. A
dark-majority box with a bright subject clips 23-24 % of the box at 255; clip edges read steep (es_n50 -0.024..-0.035 when
unclipped), noise sigma 7.4 vs 2.3-3.0 (5bu). An exposure-dependent distortion of the rb_* readings. **SIMPLIFY**: cap the
gain so p99.9 stays under white (proposed in 5bu, untested), or measure steepness on linear data.

**B4. Demosaic carrier (crosshatch)**: per-plane shrink + full-res demosaic puts a 2-px grid on the grey (5bu). Moves es_n50 by
<= 0.0008, es_q75 ~ -0.01: **no score action**; display only (Library View).

**B5. Diffraction Correction** (`field/diffraction.py:94-131, 216`): Gaussian Airy sd removed in quadrature from fa_tile75 /
fa_p steepness. Units consistent. Not applied to es_n50 (A3). **KEEP**; extend to es_n50.

### 2.3 The model (merged.py)

**C1. Stage A (rank)** — `STAGE_A` `merged.py:275-290`, `PHI :261-274`, `phi_matrix :587-597`, `centre :600-608`,
`_stage_b :665-690`.
- Weights by origin: z_fa_p 0.118, z_x_E (-0.015 + 0.05 = 0.035, c039a19 **G** "x_E rebalance"), Lx_z_fa_p -0.146, Lx_z_x_E
  -0.036, les 3.344, Lx_les -1.734 from merged14 (C); z_fa_tile75 0.600, Lx_z_fa_tile75 -0.292, tdf 2.425, Lx_tdf -0.755, tdm
  3.267, Lx_tdm -0.075 from 1415a70 (Claude Sonnet refit; eagle 5be: in-sample / oracle gains). The `merged.py:290` comment
  ("regularised pair fit; merged19 x_E rebalanced by +0.05") hides the 1415a70 provenance.
- **Stage B was not refitted** after 1415a70 changed four Stage A weights (`STAGE_B :291-299` is merged14's): b_C -0.368 was fitted
  on the merged14 C scale. Harmless for order (monotone) but p_blur3 / u_hat / px shown in Details are off-scale (debt).
- One-shot: in-burst order = order of the frame's own Stage A sum when Ln is flat in the burst (centring is one constant per
  burst). Exceptions: a missing les/tdf/tdm is imputed at the burst median (`centre`), and Ln varies inside a burst only with
  shutter/ISO changes. Small, but it is burst relativity (owner rule).
- Effective content: dominated by les, tdf, tdm (raw-unit weights 2.4-3.3 on readings with spreads of several tenths), then
  z_fa_tile75; **z_x_E (0.035 - 0.036 Ln) is zero weight**; z_fa_p small. (inferred from weights x typical spreads; eagle 5bs
  A5 shows the Stage A terms are content- and noise-dependent, "burst centring is what made them work").
- Evidence: in-burst pairs H/C/P 86.8 % (mg_rank, 5bs addendum); but on full dynamic bursts 69.8 %, BIF 67.8 % (worse than the
  one-shot u_fb 87.7 %, A5 82.2 %), pooled BIF AUC 0.467 (5bt, 5bv).
- **SIMPLIFY**: four terms at most (les, z_fa_tile75, Band Ratio, one Ln de-bias), refit once on held-out scenes with the order-
  stability table recomputed from RAWs; drop z_fa_p, z_x_E and all Lx_ terms that do not survive.

**C2. Stage B / own u_hat (fallback S)** — `merged.py:688` and `own_uhat :693-696` (merged27): u = 1.470 + 0.435 Ln - 0.368 C
(C = 0 alone) + 0 z_fa_p - 0.348 z_t75 - 0.263 z_xE + 0 les. For a frame alone only z_fa_tile75, Ln and (via the lum_z2 fill or
the MAIN median) z_xE act.
- Coefficients are a regression of **burst-median** z (merged14 v2), now applied to one frame's z: a regression-to-the-mean prior.
  A frame with no tile (z_t75 at the median) gets u ~ 1.47 + 0.435 Ln, i.e. a fixed S of roughly 25-45 whatever it looks like
  (eagle 5bj: owner-sharp 0031 / 0032 / 0348 / 1145 / 1343 / 2193 at S 25-46 on this prior; card2: fallback frames 7 % Sharp,
  82 % soft/vsoft, sharp-looking eyes at ISO 400-1600 at S 20-45, 5bn). That is a constant, not a measurement.
- The +0.435 Ln is the direct noise penalty of A6.
- Evidence for it as a rank: A3 u_fb wins N pairs 84.8 % and BIF 87.7 % (5bs, 5bv), but fails H/C/P pairs (58.4 %, 5bs).
- **SIMPLIFY**: a level model with no direct Ln and a calibrated (not regressed) scale (eagle's Joint Level classical
  calibration, 5bk), or mark no-tile frames "unreadable / at most soft" instead of inventing an S.

**C3. Edge path (`u_one` from ew_s)** — `merged.py:752-771` (535ddd1 merged18, c039a19 merged19, 9069172 merged23: all **G**).
- u_one = log2 max(D_PIX 0.9, airy, ew_s x 2^-min(ew_se, 0.5)) + l_lens; e = u_one - [log2 max(0.9, airy) + l_lens + 0.12 Ln].
- **Unit mismatch (break)**: ew_s is a Gaussian edge **sd**; D_PIX and airy are **equal-disc diameters** (`merged.py:227, 234`).
  A disc of diameter D has LSF sd D/4 (5be). Consequence: S = 100 whenever s_eff <= max(0.9, airy) 2^(0.12 Ln), i.e. edge sd up to
  ~0.9-1.0 px = a disc of ~3.6-4 px, already past the owner's sharp/slight line of 3 px (P_PX); Sharp (S >= 74) holds to s_eff ~1.22
  px sd ~ 4.9 px disc; with the se credit raw ew_s up to ~1.7 px. About 2 octaves lenient.
- **Fixed credit (rule break)**: `s_eff = s x 2^-min(se, 0.5)` (`merged.py:768-770`) shrinks the width by its own standard error,
  up to x0.71. Uncertainty is paid out as sharpness, and se rises with noise and small boxes: a noise credit (5be). R52_0805
  (owner: soft) S 98.6 with the credit, 70.4 without (5bq).
- **Eligibility thresholds**: `has_in_focus_edge` (`merged.py:752-761`): any of fa_tiles > 0, fa_tile75 > 0, x_E >= 0.70
  (hand-set), or state texture. Since x_E exists only for edge/texture states, the clause reduces to "has an ew reading"; the
  0.70 threshold is near-dead.
- Saturation: N owner-sharp 93 % at S 100, slight 88 %, soft 4/4; N AUC(S) 0.546, pairs 52 % (5bq); S ties 10 -> 114 on H/C/P
  (revert plan); 14 % of D > 12 px stack frames Sharp (protocol audit 1.5).
- Recorded decision it departs from: **owner B1 2026-10-24** "physics patch: edge sigma on the disc scale (D = 4 s), no se
  discount, hypot limit" (`notes/2026-10-24-gemini-revert-plan.md`). Not shipped (merged25 commit: "the 4*s experiment ... not
  shipped"), later superseded by the level study ("get away from it"), but main still runs the pre-B1 path.
- Counter-evidence the owner must weigh: this lenient path is what puts the owner's diag eyes (0031, 0032, 0348, 1145, 1343, 2193,
  0491) at Sharp; every one-shot level model tested so far puts them soft (5bk, 5bl, 5bm; owner "Diag wins").
- **RETIRE** (as the level reading). If kept as an interim, at minimum: D = 4 s, no se credit, hypot limit (B1 as decided).

**C4. System limit `u_limit`** — `merged.py:611-617`: log2 max(D_PIX, airy) + l_lens + BETA Ln.
- `max` replaced `hypot` in 535ddd1 (**G**, "dynamic DLA"). Blurs add in quadrature (or by MTF product), not by max; the B1
  decision says hypot. Every doc still says hypot (section 4).
- D_PIX 0.9 (388fb00, C): median in-focus floor of the owner's stacks, confirmed robust (floor medians 0.90 / 0.92 / 0.96 px by
  ISO band, 5bl). KEEP.
- AIRY_UM 0.958 um per f-number (4ff8c92, C): equal-disc diameter; consistent with diffraction.py's Gaussian 0.42 lambda N (ratio
  ~4.15 ~ 4). KEEP.
- BETA 0.12 (388fb00, C): slope of best frames of 507 unlabelled field bursts, CI 0.04-0.21; robust stack floor slope 0.01, OLS 0.47
  an artefact (5bl). Neither value supported; owner wants no fixed noise number. **SIMPLIFY -> Resolvable Blur D_n** (proposed,
  5bl: per-frame, from the frame's own cross spectrum and noise line).
- `l_lens` (`merged.py:617, 714, 771`; `rawgate.py:776-777`): **dead**. No runtime code writes an `l_lens` column (grep: only
  `analysis-scripts/fallback/` reads it); always 0. Added by 535ddd1 (**G**). RETIRE.
- `dla_fnum` (`merged.py:497-500`): no caller anywhere in the repository (grep). Debt.

**C5. `_box_z` hand rules** (`merged.py:523-564`, c5b4a01 merged20 and e61adc4 merged17, **G**):
- Ramp: when x_E >= 1.0 and sn_ref (or rb_sn) <= 5.0, ramp = (x_E - 1) / 0.32; z_t75 x (1 - 0.35 ramp); z_xE + 0.15 ramp x
  (z2 - 0.80) / 0.46 or + 0.15 ramp x (log2 cut + 3.0) / 0.5. Eight hand constants. The commit says it "corrects R52_0609 vs
  R52_0608 inversion": **tuned on a named diagnostic frame** (Case 2), against "Diagnostic cases are acceptance checks, not
  tuning targets" (AGENTS.md, Validation Integrity). It is a fixed credit / debit keyed on a pinned reading.
- Reach: z_xE changes reach only the rank (weight ~0) because any frame with x_E takes the edge path; the z_t75 debit reaches the
  rank (0.600 weight). So the ramp is a hidden rank rule for low-noise pinned-edge frames.
- lum_z2 fill: see A8.
- **RETIRE** both (B4/B5 owner decision of 2026-10-24 kept them "until the refit tests them"; the refit is the place).

**C6. Caps** (`cap_why :479-486`, ceiling `BANDS[0] - 0.1 = 73.9` at `merged.py:783`):
- motion_smear: A9 + A10. Cap form (at most likely, no graded penalty) matches the owner's smear rule (merged25). KEEP the form.
- over_noise: sn_ref > SN_MAX 13.11 (0f624c4, C; max of the pair-set frames): an extrapolation guard. As a level cap it is a noise
  effect on the level; consistent with "noise limits the max" only loosely. KEEP as a flag; consider letting the per-frame
  ceiling (D_n) do this instead.
- no_edge: no ew reading and no fa_tile75 (`has_edge_reading :447-457`). KEEP (a frame with nothing to read).

**C7. J5** (`merged.py:303-309, 865-917`): two JPEG features (fa_p, fa_tile75 of the embedded JPEG), no noise term, logistic
fitted on the retired 854 set, AUC 0.802; cuts 0.82 / 0.45; honours caps (merged26). Runs only when sn_ref is missing. A different
scale (p, not S): no number shown. **KEEP as the no-RAW fallback**, or retire to "unrated" (it scores non-CR3 files only).

**C8. Score form and bands** — `score_of :620-623`, `BANDS (74, 45, 28)` owner decision 2026-10-19. With consistent units the
bands sit at D_tot ~1.2 / 2.0 / 3.2 px while the owner's sharp/slight line is ~3 px: Probably sharp would collapse to ~5 % (5br).
Today the 2-octave lenient edge path hides this. **KEEP the form; the bands need an owner re-decision once C3 is fixed.**

**C9. p_blur3 / K_SLOPE / P_PX / p_lvl** (`merged.py:236, 300, 634-640`): p_blur3 feeds only the order (monotone in u_hat, so K
is irrelevant to it); p_lvl is a diagnostic. **SIMPLIFY**: rank by the Stage A sum directly; drop K_SLOPE / P_PX from the
runtime path.

**C10. User Fusion overlay and WSet extras** (`merged.py:313-395, 651-662`): off by default; multiplies Edges vs Detail weights.
Zero effect on the shipped model. Debt (retire with the Weight Page, or keep off).

**C11. Burst advisories** Green Detail / Burst Octaves (`advisory :576-584`; `bandladder.py` W_TERM 5.27 etc.): **zero weight**
since merged14; still computed when registration runs. Dead with respect to S, level and rank.

**C12. Outline Blur / Subject Veto** (`MAGPIE_WRONGPART`, off): `af_viewer.py:4309` subtracts 1 from the rank key of a
`wrongpart` frame. Off by default; no effect on the shipped model.

## 3. Weak spots, ranked

1. **break: edge-path level (C3)** sd-vs-diameter (x4), se credit (up to x0.71), max-limit, ew_s table floor 0.40 px. Gives the
   S of ~90 % of frames (card2: 2399 of 2621 on this path, 5bn). N AUC(S) 0.546. Departs from owner decision B1. `merged.py:752-771`.
2. **break: direct noise penalty in the fallback S (A6, C2)** +0.315 oct per Ln, owner noise rule. `merged.py:688, 773`.
3. **break: fallback S is a prior, not a reading (C2)** frames without an edge reading land at S ~25-45 regardless of content.
4. **break: exposure-dependent JPEG Box Switch (B1)** R52_2706; body-specific threshold. `rawgate.py:718-763`.
5. **drift: rank and level read disjoint readings (section 1)** the owner tunes two models; no reading that ranks also sets the level.
6. **drift: Detail SNR magnitudes in the rank (A5)** contrast / exposure / size / noise in a sharpness order; -6.2 logit on
   R52_2706. `merged.py:571`, STAGE_A tdf / tdm.
7. **drift: hand rules tuned on named frames (C5)** ramp (Case 2), lum_z2 fill, x_E +0.05, contam 0.85 (all **G**, untested).
8. **mismatch: Blur Meter cap differs between af_field and the viewer (A10)** `blurmeter.py:41` vs `af_viewer.py:2113`.
9. **drift: smear box rule absolute thresholds on the JPEG (A9)** 0.20 / 0.135 not scaled; misses most motion, false caps on eyes.
10. **drift: BETA (C4)** fixed noise number with no robust support; owner wants a per-frame ceiling.
11. **debt: Stage B not refitted after the 1415a70 Stage A change (C1)**; p_blur3 / u_hat display off-scale.
12. **debt: Scoring Tone clip (B3)** bright subject in dark box.
13. **debt: burst-median imputation of missing rank terms (C1)**.
14. **debt / dead: l_lens, dla_fnum, z_x_E Stage A weight, x_E >= 0.70 clause, Green Detail / Burst Octaves weights, User
    Fusion extras, K_SLOPE in the order path.**

## 4. Retire / keep / simplify (aim: the smallest physically clean set)

| Algorithm | Verdict | Reason (one line) |
|---|---|---|
| Edge path level (C3) | **RETIRE** | unit error + se credit + saturation; ew_s cannot carry the level (5bf) |
| se credit `2^-min(se,0.5)` | **RETIRE** | fixed credit that grows with noise |
| `l_lens` | **RETIRE** | dead, always 0 |
| `max` limit | **RETIRE** -> hypot (or D_n) | not physical; contradicts B1 and every doc |
| merged20 ramp | **RETIRE** | 8 hand constants, tuned on Case 2 |
| lum_z2 fill of z_x_E | **RETIRE** | revives a reading the lum study dropped; worst floor |
| x_E +0.05 / z_x_E in Stage A | **RETIRE** | zero effective weight |
| contam 0.85 edge gate | **RETIRE** (moot once C3 goes) | untested relaxation of own_ok |
| JPEG Box Switch | **RETIRE** | body/JPEG-engine dependent, CI touches 0, R52_2706 bug |
| Detail Contrast fa_p | **RETIRE** | small weight, worst box floor |
| Blur Meter arm of the cap | **RETIRE** | 115 false flags for 1 hit; differs by tool |
| Spectral Cutoff in the score (via ramp) | **RETIRE** | only reaches the score through the ramp |
| Green Detail / Burst Octaves | already zero weight | keep as advisories or stop computing |
| Stage B direct Ln (b_Ln) in S | **RETIRE** | direct noise penalty |
| Detail SNR tdf / tdm | **SIMPLIFY** -> Band Ratio | magnitudes; BR cancels contrast/exposure/noise |
| Stage A | **SIMPLIFY** to <= 4 terms, one refit | les, fa_tile75, Band Ratio, Ln de-bias |
| Fallback u_hat as level | **SIMPLIFY** -> calibrated one-shot level, or "unreadable / at most soft" | a prior, not a reading |
| BETA | **SIMPLIFY** -> Resolvable Blur D_n | per frame, no fixed number |
| Scoring Tone | **SIMPLIFY** gain cap | clip makes edges steep |
| Box anisotropy smear rule | **KEEP** until Burst Smear | only working smear arm; replace, do not tune |
| fa_tile75 (+ Diffraction Correction) | **KEEP** | best one-shot level reading |
| les (es_n50) | **KEEP**, RAW only, add Diffraction Correction | best rank term below ISO 6400 |
| sn_ref / Frame Noise | **KEEP** | clean noise input |
| Box Shrink k 1 | **KEEP** | measured |
| Empty Target | **KEEP** | gate, not a blur reading |
| D_PIX, AIRY_UM | **KEEP** | physics, confirmed on stacks |
| caps form (at most likely), no_edge, over_noise flag | **KEEP** | owner rules |
| J5 | **KEEP** (non-CR3 only) or unrated | different scale, rarely used |
| BANDS | **KEEP**, re-decide after C3 | lenient units hid the band scale |

What that leaves: one-shot readings fa_tile75, es_n50 (RAW, diffraction-corrected), Band Ratio, sn_ref; a limit from
D_PIX, airy and a per-frame noise ceiling; caps for smear / no edge. Every retire item above is a term the owner is currently
"fighting with the weights" over; none carries evidence that it helps.

Owner decisions this needs (not jay's to make): (1) the level conflict between stacks + N and the diag eyes (every clean
one-shot level puts the diag eyes soft; the lenient edge path is the only thing that passes them); (2) whether a frame with no
readable tile gets an S at all; (3) the bands after units are consistent.

## 5. Docs vs code

| Where | Says | Code (8a199e4) | Severity |
|---|---|---|---|
| `field/merged.py:40` docstring; `docs/STATUS.md` section 5 | u_lim = log2 hypot(D_PIX, airy) + BETA Ln | `max` (`merged.py:616`) | mismatch |
| `docs/viewer/ALGORITHMS.md` Sharpness Score row | MODEL_V merged19; "the burst's best frame b anchors u_one"; a per-frame ceiling min(u_abs, u_phys) | merged27; no anchor (one-shot); no min clamp, u_abs = u_one (`merged.py:774-775`) | mismatch |
| `docs/viewer/ALGORITHMS.md` RAW Edge Width row | "a frame that fails own_ok has no reading"; "the fifth input of the Fusion Score" | contam >= 0.85 + line_ok also reads it (`rawgate.py:521`); x_E weight ~0, ew_s sets S on the edge path | mismatch |
| `docs/viewer/ALGORITHMS.md` Detail SNR row | *(proposed)* | the dominant shipped rank term | mismatch |
| `field/merged.py:42-45` docstring | "levels ... no relative rule, no caps"; no-edge = fa_tile75 missing | caps exist (`cap_why`); no-edge also needs no ew reading (`has_edge_reading`) | mismatch |
| `field/merged.py:523-527` `_box_z` docstring | z-scoring only | ramp, lum_z2 fill, raw_cut terms not mentioned | mismatch |
| `field/merged.py:290` comment | "regularised pair fit; merged19 x_E rebalanced" | four weights from 1415a70 (focusdb refit), Stage B not refitted | mismatch |
| `field/merged.py:61-63` docstring | "The score form, D_PIX, BETA, BANDS, SN_MAX, the caps and J5 are unchanged" (merged14) | score form changed in merged18-23 (edge path, max limit) | mismatch (stale history) |
| `docs/STATUS.md` header | "As of fa754e3, 2026-10-18", merged12n provisional | merged27 | mismatch |
| `docs/STATUS.md` "Off by default: Blur Meter" | off | module default on; af_field always rates | mismatch |
| `notes/eagle/KNOWLEDGE.md` 5bk vs 5bq | Band Ratio "tdf - tdm" vs "tdm - tdf" | sign inconsistent in the notes | debt |

Version constants: STATUS table, ALGORITHMS Fusion row and code agree at merged27 / t33 / ps12 (fixed in fce69fa).

## 6. Hard rules checked

- Runtime imports: not re-run (`tools/check_imports.py`); no new import seen in the read files.
- No absolute paths in this note.
- Previous checkpoint (2026-10-24 gemini-window) items in this area: Wiener attenuation reverted (ed54912, fixed); CADG /
  STAGE_A_STATIC removed (3824e10, fixed); graded smear penalty removed (fixed); fabricated blur_px removed (c24, fixed); B1 physics
  patch **not done** (open, C3); B4/B5 untested inputs still in (open, C5).

## 7. Not checked

- No numbers recomputed (no viewer, no pairval run); effective Stage A term spreads are inferred from weights, not measured.
- sharplib `bk_top_ratios` C source (box_mb) not located; Python reference read instead.
- crxfast shrink internals beyond eagle 5bi.
- Subject zone burst scoring path (`zone_merged`) beyond the caller map.
- Whether af_field and viewer caches can mix rows rated with and without the Blur Meter.
