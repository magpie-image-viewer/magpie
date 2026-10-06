# Checkpoint: rawnoise-decompose (2026-10-06)

Validator: jay. Base commit `73df8c9` on `main` (research checkpoint, not a release). Scope: the three focus readings
the rawnoise picker shows (RAW Detail v1, RAW Detail v2, JPEG J5), their components from the raw input to the final
number, their coherence with each other, the picker, the base builder and the docs, and a plan to test every
component against the user's labels. Nothing was edited; this note is the only file written.

The question behind it (the user, relayed by magpie): JPEG excels at contour sharpness (leaves and sticks over a
blurred background); the RAW readings fall apart on extreme bokeh but are much better on flat detail; v2 seemed closer
to JPEG on edges. Decompose v1 and v2 completely and find which components agree with the user's judgement.

Evidence labels used below: **verified** = I read the code line or computed the number myself in this run;
**inferred** = reasoning from the code, not measured. Every prediction of a component's response to content types is
inferred unless it says otherwise.

Paths: `MAGPIE_SCRATCH` = the scratch area (`<scratch>`); `$RN` = `$MAGPIE_SCRATCH/rawnoise`; v2 =
`analysis-scripts/rawnoise/rawdetail_v2.py`; v3 spike = worktree `.claude/worktrees/agent-ab80adf8fb8034a71`
(branch `rawnoise-v3`, uncommitted `analysis-scripts/rawnoise/v3/`), outputs in `$RN/v3/`.

## 1. Chain map

```mermaid
flowchart LR
  CR3[CR3 file] --> DEC[rawcrop.sensor: Bayer window = box +-16 px<br/>rawfeat_cpp.box_window]
  CR3 --> JPG[embedded JPEG]
  DEC --> DS[Dark Strip: rawfeat.measure_rows / ob_measure<br/>black per plane, obv = strip variance]
  DS --> V1[v1 lum_features<br/>G=G1+G2 x RB=R+B cross, 4 planes]
  DS --> V2[v2 compute<br/>G1 x G2 cross, 2 planes]
  DEC --> V1
  DEC --> V2
  NA[NOISE_A table by ISO] --> V1
  POOL[v2 pooled gain a, nf per key<br/>model, ISO, shutter, bits] --> V2
  V1 --> P1[lum_r2post, lum_z2_log10]
  V2 --> P2[r2post_v2, state, raw_tr2, raw_sigma]
  JPG --> LIB[sharplib measure_u8: es_c50, es_n50, ob_q25, es_q75, hf_snr, noise_sigma, ob_med]
  LIB --> J[fa_p, fa_tile75, fa_hf, fa_ob, fa_sn]
  BURST[burst.py es] --> J5
  J --> J5[J5 logit, merged.py]
  P1 --> M4[merged4: J5 terms + RAW terms x Ln<br/>Ln = clip log2 fa_sn/s0]
  J --> M4
  P1 --> PX[picker 'RAW v1' = RAW part of merged4<br/>readings.v1, disagree.raw_proxy]
  J --> PX
  P2 --> PV2[picker 'RAW v2' = r2post_v2 rank]
  J5 --> PJ[picker 'JPEG' = J5 rank]
  PX --> RK[percentile rank within stratum folder/ISO band<br/>SHARP >= 0.67, SOFT <= 0.33]
  PV2 --> RK
  PJ --> RK
```

Runtime vs research:

- Runtime (shipped): v1 only, through `field/rawgate.py` `features` (:446-501) → `field/rawfeat_cpp.py`
  `lum_features` (C++ `sharp_raw_lum_features`, numpy fallback `field/rawfeat.py:189-268`) → `field/merged.py`
  `MAIN` (MODEL_V `merged4`). Gated by the Noise Gate (`rawgate.py:55`, GATE_V `g5`).
- Research (throwaway): v2 in `rawdetail_v2.py` (`prepare` :568, `compute` :441), the picker in
  `analysis-scripts/rawnoise/picker/` (`readings.py`, `measure.py`, `grid.py`, `build_picker.py`), the base builder
  `analysis-scripts/rawnoise/disagree.py`, the v3 spike.

Checked equalities (verified in this run):

- The v3 numpy replica of v1 (`v3comp.py` `v1_components`) equals the C++ runtime output on the 296 pick tiles:
  max |d| 7e-5 on `z_B2`, 1.1e-3 on `z_REF`, 2.8e-6 on `lum_r2post`, 9.5e-7 on `lum_z2_log10` (relative ≤ 4.5e-5).
  The v1 intermediates in `$RN/v3/*.csv` can therefore stand for the runtime v1.
- The v3 v2 replica equals `$RN/merged854/feat854.csv` exactly on all 854 rows (`r2post_v2`, `z_REF`, state, pooled
  `a` and `nf`: max |d| 0).

## 2. Component map

Notation: plane = one Bayer colour plane (R, G1, G2, B) at half resolution; f = radial frequency in cycles per sensor
px (Nyquist of the full grid is 0.5, of a plane 0.25); DN = digital numbers above black.

### 2.1 Shared front end (v1 and v2)

- **Window**: `rawfeat_cpp.box_window` (`field/rawfeat.py:523-539` reference) = the box ±16 sensor px (`MARGIN`,
  :37), even corners. v2 `prepare` uses the same window (`rawdetail_v2.py:568-652`).
- **Black and read noise**: Dark Strip, `rawfeat.measure_rows` (:427-462) and `ob_measure` (:282-362): black per
  plane and `obv` = per-plane variance of the left-margin strip after column means are removed (`ob_variances`
  :152-160). Units DN, DN². Physical response: none to content; it is the read-noise floor.
- **Plane split**: black-subtracted, mean-removed planes (v1 :222-236; v2 `split`). Mean m (DN) drives shot noise.

Prediction for the shared part: content-neutral. One caveat (inferred): column means are removed from the strip
variance (:152-160), so column-pattern noise is not in `obv`; any column or row banding in the window is not in the
noise model of either version.

### 2.2 RAW Detail v1 (runtime, `field/rawfeat.py`)

- **Cross spectrum** `cross = Re(Fg · conj(Frb))` (:239), g = G1+G2 and rb = R+B zero-filled on the full grid, one 2D
  Hann over the whole window (:226), `w24 = Σwin²/4` (:227). Units DN²·(Hann). Expected value = the part of the
  image common to green and to red+blue; independent shot and read noise cancel in expectation.
  - (a) contour over blur: inferred positive and strong for a luminance edge; **small, zero or negative for a
    chroma edge** (green leaf on brown, orange or red bokeh: G rises where R falls), because the G and RB edge
    profiles have opposite sign.
  - (b) extreme bokeh: true signal near zero in REF and B2; the cross is left with noise variance and any
    **correlated pattern**: R shares rows with G1 and B shares rows with G2, so row banding is common to g and rb
    and appears as positive "signal" on the fy axis (inferred; same for any column banding across the pairs).
  - (c) flat fine texture: positive where texture is achromatic; four planes give the best SNR of the three readings.
- **Bins** (`_bins` :166-186): 10 radial bins of 0.025 (EDGES :66), REF = bins 2-3 = 0.05-0.10 (:67), B2 = bins 6-9
  = 0.15-0.25 (:68). Axis lines are kept. The diamond test `|fx|+|fy| < 0.5` (:175) never removes a cell because
  `fr < 0.25` already bounds it (debt).
- **Noise model**: per plane `n = (a(ISO)·max(m,0) + obv)·w24` (:245), `a` from the `NOISE_A` table (:75-89);
  cross variance per cell `vpb = (nG1+nG2)(nR+nB)` (:246). Units DN⁴.
- **z** = band sum / sqrt(vpb · Σ cells) (:248-249). No Hann correlation correction: on white noise the sd of z is
  about 1.9, not 1 (the v2 spike measured the factor, `rawdetail_v2.py:59`). Inferred effect with the table vs the
  measured gain (a ≈ 2.633·ISO/1000 on the R5 Mark II, `notes/2026-10-06-rawdetail-v2-spike.md`): `NOISE_A` is not
  monotone in ISO (2500: 18.52, 3200: 14.48, 5000: 17.77, 6400: 14.51) and is 0.86× (6400) to 2.81× (2500) the
  measured gain. Net z scale vs a calibrated z: about 1.9-2.6× too high where read noise dominates (dark bokeh),
  about 1.1× where shot noise dominates; ISO 6400 about 2.2× too high, ISO 2500 about 0.68×.
  - (b) bokeh: z inflated exactly where the signal is absent, so the shrink below lets noise and pattern through.
    Consistent with the spike's Test A (Dark Strip windows read "sharp" in 58 % of cases for v1, 0 % for v2; sd of
    z_B2 2.59 for v1 vs 1.03 for v2).
- **r2** = log10(max(S_B2, 1e-3·|S_REF|) / S_REF), NaN if S_REF ≤ 0 (:254); NaN → rhat = -3 (:256).
  - **White-noise reference value (verified on the tile and 854 windows):** a residual with a flat spectrum gives
    r2 = log10(cells B2 / cells REF) = **+0.73** for v1 (+0.63 for v2), far above the median of the 854 AF boxes
    (v1 post -0.85). Any noise or pattern left in the cross spectrum pushes r2 toward "extremely sharp". This is the
    central mechanism of "RAW falls apart on bokeh": the ratio estimator has no floor when S_REF is near zero.
  - (a) contour: an ideal step edge has power ∝ 1/f² along one line, giving r2 ≈ -0.57 before the lens and pixel
    MTF; blur lowers it. A blurred background inside the same window adds low-frequency power to REF and pulls r2
    down, so the whole-window ratio is **diluted by the bokeh area** (inferred). A chroma contour can make S_B2 or
    S_REF negative → r2 = -3 or NaN → "very soft" (inferred; counts with S_B2 ≤ 0: 1 of 296 tiles, 11 of 854 AF
    boxes, verified).
  - (c) texture: r2 high and well measured.
- **Shrink**: v = (1/max(z2,0.3)² + 1/max(zr,0.3)²)/ln10² (:255); `lum_r2post` = precision-weighted mean of rhat and
  the prior -1.5 (variance 0.25) (:257). `lum_z2_log10` = log10(max(z_B2, 0.3)) (:260).
  - (b): with inflated z the data weight stays high, so bokeh windows keep a noisy r2 instead of falling back to
    the prior (inferred).
- **The picker's "RAW v1"** is not `lum_r2post`. It is the RAW part of the merged4 logit,
  Σ (w + wl·Ln)·z_k over `lum_r2post` and `lum_z2_log10` (`picker/readings.py:50-63`, `disagree.py:299-312`), with
  Ln from the **JPEG** noise `fa_sn` (`field/merged.py`). At Ln = -0.395 the `lum_z2_log10` weight is about -0.07;
  at Ln = 1.319 about 1.16 and the `lum_r2post` weight about 1.95. The v1 reading therefore mixes a JPEG
  measurement into its scale and flips the role of z between low and high JPEG noise (verified arithmetic from
  `merged.py` MAIN).

### 2.3 RAW Detail v2 (research, `rawdetail_v2.py`)

- **Cross spectrum** G1 × G2 only (`g1g2_spectrum` :130-153): two green planes that share neither rows nor columns,
  Hann sampled at the plane positions, half-pixel phase applied.
  - (a): luminance and chroma contours both read positive (green carries the edge), so v2 **behaves like JPEG
    luma**, which is green-weighted (inferred: main candidate for "v2 closer to JPEG on edges").
  - (b): row and column pattern does not correlate between G1 and G2 (inferred), so pattern does not read as signal.
  - (c): half the planes of v1, so lower SNR on fine low-contrast texture; S_B2 ≤ 0 on 31 of 854 AF boxes vs 11 for
    v1 (verified), and the 854 study found v2 worse at ISO ≥ 6400 (-0.121 [-0.235, -0.044],
    `notes/2026-10-06-rawnoise-auc854.md`).
- **Bins**: fine bins of 0.0125 (`FEDGES` :27-28, bin i = [0.0125(i+1), 0.0125(i+2))). **REF_BINS (4..7) cover
  0.0625-0.1125 and B2_BINS (12..18) cover 0.1625-0.25** (verified), not the documented 0.05-0.10 and 0.15-0.25 of
  the comments (:30, :32) and of v1. See finding M1.
  - (a): the shifted REF leaves out 0.05-0.0625, where a blurred background holds most of its power, so the v2 ratio
    is **less diluted by bokeh** than v1 (inferred; the bin error may be part of why v2 looks closer to JPEG on
    contours).
- **Axis drop** `AXIS_BINS = 1` (:35, applied :103-105): cells within one bin of fx = 0 or fy = 0 are dropped.
  - (b): removes the row and column pattern lines (good).
  - (a): a long horizontal or vertical stick puts nearly all its energy on one axis line (Hann spreads it over about
    ±1 bin), so v2 is **nearly blind to axis-aligned contours**; for slightly tilted ones it removes more REF than B2
    cells and biases r2 up (inferred). In the 32-px plane tiles about 40 % of the REF cells fall on the axes.
- **Noise model**: N = (a·m + b)·e·nf(f) per green plane, var0 = N1·N2/2 (`compute` :441-564); a is the pooled gain
  per key (`pool_noise` :283-297, median of `fit_gain` :212-233 over the frames of a key), b from the Dark Strip,
  nf = the high-band noise factor (`_nf_of_f` :311-313: 1 up to 0.10, linear to nf at 0.15; NF_DEFAULT 0.88 :47).
  z is divided by the measured Hann factor (`HANN` :59: 1.90 for REF and B2).
- **State** (:480): `nodetail` if z_REF < 3 → post = -1.5, sd 1.0 (:487-491); `detail` if z_B2 ≥ 3; else `lowsnr`.
  - (b): bokeh lands in `nodetail` (a constant at the prior, ranked as soft) or `lowsnr` (strong shrink toward the
    prior). Note: on the 854 table 14 rows are `nodetail` but the study kept 3 of them; the other 11 coincide with
    the JPEG No-Edge rows that merged4 drops (counts verified, overlap inferred from 14 - 3). **Extreme bokeh is
    therefore almost absent from the 854 evaluation**; only the pick tiles can test it.
- **Posterior**: v1's formula with the Hann-corrected z (:486-491). Units log10 power ratio.
- **raw_tr2 / raw_tz** (:507-526): 32-px plane tiles at hop 16, tiles with REF z > 3 (factor 1.70) selected, pooled
  log10(Σ high / Σ REF). Expected: a best-tile ratio that ignores the bokeh tiles, like JPEG's `fa_tile75`
  ((a) strong; (b) undefined when no tile passes; (c) good). **Not used by any reading or verdict.**
- **raw_sigma** (`_fit_sigma` :372-408): profile fit of C = A·f^-β·s2·exp(-4π²σ²f²) with the system MTF (`sys_mtf2`
  :411-418) and the strip floor (`strip_floor` :421-438); states unknown / measured / lowerbound (:528-561).
  (a): a thin twig (2-3 px) fits like σ ≈ 1 even when sharp, and a window of contour plus bokeh breaks the
  single-σ model (inferred). Not used by any reading.

### 2.4 JPEG J5 (runtime, `field/cppmodel.py`, `field/merged.py`)

- sharplib `measure_u8` on the embedded-JPEG luma (in-camera demosaic, sharpening, noise reduction), then
  `legacy_fa` (`cppmodel.py:149-173`): `fa_tile75 = es_q75` (edge steepness, 75th percentile over tiles: decided by
  the crispest edges, `docs/viewer/FOCUS-MODEL.md:134`), `fa_hf = 1.5·hf_snr + 0.75` (detail over grain),
  `fa_sn = noise_sigma`, `fa_ob = ob_med` (median outline blur), `fa_p` = the contrast model on `es_c50`, `es_n50`,
  `ob_q25` (`lib_level`, :195-199). `es` = the burst focus score (`field/burst.py`), relative within the burst.
- J5 weights (merged.py): `fa_tile75` 1.199, `fa_p` 0.360, `fa_hf` 0.255, `es` -0.131, `fa_ob` -0.066, bias 0.643.
  - (a): `fa_tile75` + `fa_p` reward one crisp coherent edge anywhere in the box, regardless of the bokeh area:
    **this is why JPEG excels on contours** (inferred; the same property is the documented failure on R52_6469).
  - (b): no coherent edges → low `es`/`fa_tile75` or No-Edge → soft; in-camera NR keeps the grain from looking like
    detail (inferred).
  - (c): NR and the edge-based features miss fine low-contrast texture; `fa_hf` is the only texture term and has a
    small weight (inferred: RAW wins here).
- In the picker a tile's `es` is the frame's AF-box value (`picker/measure.py:182-184`, marked approximate), so the
  JPEG reading of a tile carries a frame-level, burst-relative term.

### 2.5 Summary of the explanation (all inferred)

- "JPEG excels on contours": `fa_tile75`/`fa_p` are best-tile, edge-coherence statistics; the RAW readings are
  whole-window spectral ratios diluted by the bokeh share of the window.
- "RAWs fall apart on extreme bokeh": the ratio r2 has no floor when S_REF → 0 and tends to +0.73 (v1) / +0.63 (v2)
  for any white residual; in v1 the residual is large because z is not Hann-corrected, the `NOISE_A` table is off
  by 0.86-2.81× and row/column pattern is common to G×RB and kept on the axis lines.
- "RAW better on flat detail": the in-camera NR removes fine texture before J5 sees it; the RAW cross spectrum keeps
  it, v1 more than v2 (four planes).
- "v2 closer to JPEG on edges": green-only cross (chroma edges no longer cancel), the axis drop (no pattern), the
  Hann-corrected shrink, and the shifted bands (REF starts at 0.0625, less bokeh power). Against it: the axis drop
  blinds v2 to horizontal and vertical sticks.

## 3. Findings

Counts: break 1, mismatch 5, drift 1, debt 4.

### Break

- **B1 (verified): the round-2 tile labels are derived from the readings themselves.** `label = 1` if the chosen
  reading's tile rank ≥ 0.67, `0` if ≤ 0.33 (`v3/feat_tiles.py:60-64`, worktree; the same rule as the picker's
  verdicts, `picker/readings.py:14`). On the 296 picked tiles: pick J 160, v1 49, v2 87; labels sharp 244, soft 27,
  mid 25; **22 of the 27 soft labels come from J picks**. Any component of the chosen reading (or correlated with
  it) predicts the label by construction, so a univariate AUC on this label favours J components and is not a test
  of agreement with the user. It also leaves only 27 negatives. Fix: evaluate with the pick as the outcome
  (which reading the user agreed with) and leave-reading-out AUC (section 4.2), and treat the 854 graded frames as
  the primary label set.

### Mismatch

- **M1 (verified): v2 bands are one fine bin above their comments and above v1.** `REF_BINS = (4, 5, 6, 7)` "0.05-0.10"
  (`rawdetail_v2.py:30`) covers 0.0625-0.1125; `B2_BINS = range(12, 19)` "0.15-0.2375 … the last bin 0.2375-0.25"
  (:32-33) covers 0.1625-0.25. Correct indices: REF (3, 4, 5, 6), B2 range(11, 19). Every v1-vs-v2 r2 comparison in
  `notes/2026-10-06-rawdetail-v2-spike.md` and `notes/2026-10-06-rawnoise-auc854.md` mixes the cross-spectrum change
  with a band change. `Z_HI_BINS` (:34) is correct. Fix: decide whether the shifted bands are wanted (they may help
  contours); rerun both bandings from the per-bin columns in `$RN/v3/` (`v2_binNN_*`) rather than recomputing.
- **M2 (verified): the picker's "RAW v1" is not a RAW-only reading.** `readings.v1` (`picker/readings.py:50-63`) and
  `disagree.raw_proxy` (`disagree.py:299-312`) use Ln from the JPEG `fa_sn`; the picker shows it as "RAW v1" and
  the user judges "RAWs" from it. The v2 reading is plain `r2post_v2`. The two RAW readings therefore differ in kind,
  not only in algorithm. Fix: show and label `lum_r2post` (or a fixed-Ln proxy) as the v1 RAW reading, or name the
  current one "merged4 RAW part".
- **M3 (verified): the readings are ranked against different references.** J5 and v1 tile ranks use all rows of the
  stratum in `base/frames.csv` (`picker/measure.py:95-102`); v2 uses the 80-frame ref sample of `v2.csv`
  (`measure.py:103-106`, `build_picker.py` REF_PER_STRATUM 80). All references are AF boxes, while picks are
  256-px grid tiles (`grid.py:21`, `pt_size` 256 on all 296 rows): tile windows have a median of 82944 sensor px²
  vs 56644 for the 854 AF boxes, yet median v1 z_B2 33 vs 116 (verified), so tiles sit low in an AF-box ranking for
  content reasons. The verdict thresholds 0.67 / 0.33 then mean different things for the three readings. Fix: rank
  all three against one reference set of the same window kind (the v3 `refaf_feat.csv` is a start; it holds only
  the new columns).
- **M4 (verified): ISO source differs between v2 and runtime v1.** v2 `prepare` takes the maker-note ISO
  `inf['iso']` (`rawdetail_v2.py:600`); `rawgate.features` passes `row.get('iso')` to `lum_features`. On frames
  where they differ (auto ISO, expanded ISO) the noise models disagree. Not checked how often they differ. Fix: use
  one ISO source in both.
- **M5 (verified): `$RN/CONTEXT.md` is stale.** :65 says `merged_v2.csv` "is NOT available"; it is in
  `$RN/merged854/`. :37 and :40 describe v1 bands only and do not mention v2. Fix: update CONTEXT.md (scratch, not
  tracked).

### Drift

- **D1 (inferred): v3 thresholds are tuned while the label set is fixed.** `EDGE_CELL_MIN` in `v3comp.py:23` is
  being tuned now (sparrow progress line); the content classes `cls_edge`, `cls_texture`, `cls_bokeh`,
  `cls_featureless` (:26-40) are the strata of the planned AUC. If thresholds are tuned by looking at labelled
  tiles, the stratified AUCs are optimistic. Recorded decision this departs from: the project's habit of
  out-of-fold or fixed-before-evaluation settings (`docs/viewer/FOCUS-MODEL.md:451`, refit-per-fold as the honest
  estimate). Fix: freeze the class thresholds on synthetic or unlabelled tiles (`test_v3feat.py` style) before the
  AUC run, and say so in the spike note.

### Debt

- `rawdetail_v2.py:32-33`: `B2_BINS` assigned twice; the comment contradicts the indices.
- `rawdetail_v2.py:619`: dead term `(box[0] - box[0])` in the noise-tile exclusion.
- `field/rawfeat.py:175`: the diamond test `|fx|+|fy| < 0.5` is always true under `fr < 0.25`; the docstring (:13)
  presents it as a noise argument. Harmless (C++ has no such test and matches).
- `build_picker.py` `stage_v2`: v1 intermediates are computed with v2 (`v1_values`) but not written to `v2.csv`
  (extrasaction ignore). The v3 spike now covers this.

### Docs

- `docs/viewer/ALGORITHMS.md:35` (RAW Detail) and `docs/viewer/FOCUS-MODEL.md:476` describe v1 at the level of
  "fine-detail features against the noise model"; they do not state the bands, the G×RB cross or the prior. No
  contradiction found with the shipped v1. v2 and v3 are research and correctly absent from the algorithm map.

## 4. Decomposition test plan

### 4.1 Label sets

1. **854 graded frames** (`$RN/merged854/merged_v2.csv`: `y` and `grade`, `burst`, `iso`, joined by `path` to
   `$RN/v3/feat854_v3.csv` and `$RN/merged854/feat854.csv`). Independent human grades of the AF box. Primary set.
   Drop the 15 No-Edge rows only for merged-model comparisons, not for the single components (they are the bokeh
   cases). Two targets as in the auc854 note: sharp vs rest, and sharp+slight vs soft+verysoft.
2. **Round-2 picks** (`$RN/pick/picks-round2-final-20261006-224619.csv`, last row per `rel`, 296 tiles, all 256 px,
   `nosharp` 0 on all). Content-specific secondary set. Use two outcomes:
   - (i) **pick outcome**: for each reading X, "user chose X" (1) vs "user chose another reading" (0), on tiles where
     X disagrees with at least one other reading. Components are scored on how well they predict that the
     reading they belong to is right; this has no circularity.
   - (ii) **derived tile label** (B1) only with leave-reading-out: evaluate a component of reading X on the tiles
     where the pick is not X (for v1 components: J and v2 picks, 247 tiles; for v2: 209; for J: 136). Report n and
     negatives; with 27 negatives in total some cells will be counts only.

### 4.2 Statistic

- Univariate AUC per column, direction fixed in advance from section 2 (higher = sharper unless marked), with a
  burst-level bootstrap (2000 resamples of bursts, percentile 95 % CI), as in `analysis-scripts/rawnoise/auc_analyze.py`.
- Paired differences for the key pairs on the same rows (v1 vs v2 version of the same intermediate; whole-window vs
  best-tile; original vs corrected banding).
- Strata: ISO band (`lt1600`, `1600-5000`, `ge6400`, the base builder's `iso_band`) × content class. Content class
  from the v3 columns `cls_edge`, `cls_bokeh`, `cls_texture`, `cls_featureless` (dominant class, or share > 0.5)
  with the thresholds frozen first (D1). Add a JPEG-side stratifier as a cross-check, because the v3 classes are
  themselves RAW measurements: `fa_tile75` missing or low = no edge, `fa_hf` high = texture.
- For the tiles also report the user's pick share per stratum (which reading wins on edge tiles, on bokeh tiles, on
  texture tiles): the direct test of the user's observation.

### 4.3 Columns (with where they live)

Window and noise:

- `v1_mean_*`, `v1_var_*` (obv), `v1_a_iso`, `a_frame`, `v2_a_used`, `v2_nf`, `sig_dn`, `sig_el`, `tile_dn`,
  `rel_p90`: brightness and noise context (stratifiers, not predictors).
- Derived: `a_ratio = v1_a_iso / a_frame` (table vs measured gain), the expected v1 z scale error.

v1 chain:

- `v1_bin{0..9}_x / _n` → recompute S, z, r2 with: (A) as shipped; (B) z / 1.9 (Hann corrected); (C) noise with
  `a_frame` instead of `NOISE_A`; (D) B and C together. Columns `v1_S_REF`, `v1_S_B2`, `v1_z_REF`, `v1_z_B2`,
  `v1_r2_raw`, `v1_w_data`, `v1_post`, `v1_z2_log10`, and the picker proxy `v1_tot` with `v1_Ln`.
- Expected (inferred): on bokeh tiles, A worse than D; on texture, all similar; on edges, chroma-edge tiles drive
  v1 errors (low or -3 r2 at a sharp contour).

v2 chain:

- `v2_bin{00..18}_sx / _n / _n2 / _N1 / _N2` → recompute with (E) shipped bands, (F) corrected bands REF 3-6,
  B2 11-18, (G) bands of F with the axis cells kept (needs a new column, see 4.4). Columns `v2_z_REF`, `v2_z_B2`,
  `v2_r2_raw`, `v2_w_data`, `v2_post`, `v2_state`, `v2_r2_ub`, `raw_tr2`, `raw_tz`, `v2_tile_r2_sel_*`,
  `v2_tile_sel_share`, `raw_sigma` (with `raw_sigma_state`), `v2_z_hi`.
- Expected (inferred): `raw_tr2` and `v2_tile_r2_sel_q75` are the RAW analogues of `fa_tile75` and should win on
  edge tiles; `v2_post` should lose there to them.

JPEG chain:

- `fa_tile75`, `fa_p`, `fa_hf`, `fa_ob`, `fa_sn`, `es` (approximate on tiles), `j5_tot`.

v3 new columns: `flat_share`, `flatmid_share`, `ed_w_med`, `ed_w_q25`, `ed_cnr_med`, `ed_gmax`, `ed_noise_ratio`,
`cls_*`.

Historical: `merged_v2.csv` already holds older study features (`n_lum_r1`, `n_lum_r3`, `n_lum_zref`,
`n_t_lum_r2_75`, `n_t_lum_r2_max`, `n_t_lum_z2_max`, `n_lum_cent`) on the 854 frames: other band ratios and tile
maxima of v1, usable as extra decomposition columns without new decodes.

### 4.4 Alignment with the v3 spike (`$RN/v3/`)

Present (verified headers): `tiles_feat.csv` (296 rows, 283 columns: pick, label, tile ranks, every v1_* and v2_*
intermediate including per-bin sums, JPEG features, v3 classes), `feat854_v3.csv` (854 rows, the same v1_*/v2_* and
v3 columns, joined by `path`), `refaf_feat.csv` (722 rows, only the v3 columns at the AF box of the v2 ref sample).

Not exposed (needed for the hypotheses above):

- v1 per-bin sums **with the axis lines removed**, or the axis-line share of S_REF and S_B2 (tests the pattern-noise
  mechanism of v1 on bokeh).
- v1 cross split into G×R and G×B, and the G1×G2 cross on v1's 0.025 bins (separates "chroma edge" from "pattern"
  as the reason v1 and v2 differ on contours).
- v2 per-bin sums with the axis cells kept (G above).
- A chroma-edge indicator: sign and magnitude of the G vs RB correlation of the high-pass in the window.
- JPEG intermediates behind `fa_p` (`lib_es_c50`, `lib_es_n50`, `lib_ob_q25`, `lib_tiles_c`, `lib_tx_ok`): `measure_u8`
  returns them but `feat_tiles.py` keeps only the `fa_*` columns.
- A tile-level `es`: the tile carries the frame's AF-box `es`.
- v1 and J5 tile ranks against a tile-sized reference (M3); `refaf_feat.csv` lacks the v1_*, v2_* and JPEG columns.

## 5. Woodpecker runs

None. Every link in this checkpoint is research code or numbers, settled by reading and by the CSV checks above.

## 6. Not checked

- How often the maker-note ISO and the row ISO differ (M4).
- Whether `NOISE_A` was fitted on G1+G2 sums (the possible cause of its 0.86-2.81× swing); the fit script was not
  read.
- The size of row/column pattern noise on the R5 Mark II at each ISO (the v1 bokeh mechanism is inferred from the
  plane geometry and from Test A, not measured per axis line).
- The real response of each component on contour, bokeh and texture tiles: section 2 predictions are inferred; the
  plan in section 4 measures them.
- `picker/grid.py` beyond its ranking path and tile geometry; `m854_feat.py` and `auc_v2feat.py` beyond the columns
  they write (the v3 replica matches `feat854.csv` exactly, so their outputs were taken as given).
- The previous checkpoint (`notes/2026-10-05-checkpoint-follow-vs-rating.md`) covers Follow vs Rating mode, a
  different area; its findings were not re-checked here.
