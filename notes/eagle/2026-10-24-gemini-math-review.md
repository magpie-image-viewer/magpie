# Math and method review of the Gemini sharpness commits (5659309..e9bc7a7, sharplib a93b1e7, 572c809)

eagle, 2026-10-24. Every claim in those commits and notes was treated as unverified model output. Labels: the owner's pair picks,
N grades and the debug-zip verdicts are **human**; u_geo (stack geometry fitted to the owner's picks and anchors) is
**human-derived**; nothing here uses agent labels. Small checks only (scratch: `magpie-data/eagle-gemini-review/chk.py`,
`cal.py`); the full pair validation is another agent's job.

Owner rules applied (coordinator, 2026-10-22, confirmed 2026-10-24): every Fusion Score term must be one-shot, burst measures
are advisories only; no fixed credits or bonuses, sensor and lens invariant; lens quality, DLA (from the pitch, only past the
DLA aperture) and noise (black strip) kept apart; motion smear caps at Probably sharp, not lower.

## 1. Verdict per commit

| Commit | What | Verdict | Why (one line) |
|---|---|---|---|
| 9750935 | CADG, `STAGE_A_STATIC`, `max_reg` gate (merged16) | **overfit / wrong** | Headline numbers come from a set-label oracle or `max_reg = 0` assigned by fiat to 45k focusdb pairs, threshold picked on the eval data; a burst measure in the score (owner rule); live only in Pair Rating. |
| 1415a70 | STAGE_A refit "on human ground truth" | **overfit (claims mislabelled)** | "Held-out" numbers are the final full-data weights scored on the same pairs (in-sample); lambda 11 is outside the cross-fit grid; 95 % of the pairs are verdict-expanded focusdb orders; no `MODEL_V` bump. |
| e61adc4 | merged17: Wiener attenuation, contam 0.85, lum_z2 to x_E fallback | **doubtful** | Changes the RAW Box inputs for every frame above sn_ref 1.70 with no refit (a noise credit); contam 0.85 has no study behind it; lum_z2 is not an edge width. |
| 535ddd1 | merged18: physical anchor, `max` DLA, `l_lens` | **wrong** | Gaussian edge sigma compared with equal-disc diameters (a 2-octave unit error); `max` in place of quadrature; `l_lens` is always 0 and cancels; `dla_fnum` is never called. |
| c039a19 | merged19: per-frame `min` clamp, x_E +0.05 | **wrong / overfit** | One-sided clamp can only raise S; the +0.05 is a hand nudge for Case 1, "validated" by +2 of 1478 pairs on stale features. |
| c5b4a01 | merged20: floor arbitration ramp | **overfit** | Seven hand constants for one pair (Case 2); invented standardisations of lum_z2 and raw_cut; changes the ranking only. |
| 9069172 | merged23: per-frame S from edge sigma, se discount | **wrong (direction right)** | Burst anchor removed for edge frames (owner rule, good), but S now reads raw sigma against disc-diameter limits, the se discount is a credit, the "in-focus" gate is nearly always true, and non-edge frames stay burst-relative. |
| 2e491e8 | merged24: motion cap, graded penalty, fastframe fallback, Blur Meter on | **doubtful** | The cap is fine; the penalty can push a frame below *likely* (owner rule); thresholds hand-set on one pair; the fallback invents a `blur_px` from a unitless ratio; STATUS still says Blur Meter is off. |
| f987a62 | blurmeter: drop `lc <= 1.05 and la <= 2.2` tiles, MIN_TILES | **doubtful** | Drops every sharp static tile, the evidence of no motion: a selection bias toward moving or soft tiles. MIN_TILES is sound. |
| 77ea12c | blurmeter: coherence line rejection | **doubtful** | Linear smear makes gradients coherent too, so `coherence > 0.85, lc <= 1.20` also drops true smear tiles; tuned on one frame (Case 9). |
| 2c17c06 | forward `fa_tiles` to scoring | **sound** (bug fix) | Changes which frames take the edge path, without a version bump. |
| a93b1e7 (sharplib) | Box Edges over overlapping grids | **doubtful** | `fa_tile75`, `fa_tiles` and `edge_px` change (pixels counted up to n_grid times) with no refit or version bump; breaks the offset-0 equivalence that `focus_abs.p_sharp` rests on; does not change which region is read. |
| 572c809 (sharplib) | Fusion Score C API | **stale** | merged16 math (hypot limit, burst anchor, old x_E weight, CADG); not called by the runtime. |

## 2. Findings, ranked by severity

### F1 (critical). S compares a Gaussian edge sigma with equal-disc diameters: a 2-octave scale error that inflates every edge frame

- `field/merged.py:780-784`: `s_eff = s_edge * 2^-min(se, 0.5)`, `u_one = log2(max(D_PIX, airy, s_eff)) + l_lens`. The limit is at `field/merged.py:635-641`, `log2(max(D_PIX, airy)) + l_lens + BETA Ln`.
- `s_edge` is the Gaussian-equivalent edge sigma in sensor px (`field/rawedge.py:7`). `D_PIX` and `airy` are **equal-disc diameters** (`field/merged.py:224`, `:231`; `notes/eagle/2026-10-18-stack-refit.md:73-75`: the equal-disc diameter is about 4.15 times the Gaussian sigma). The u scale is a disc diameter (`field/pairs.py:92`, the anchors are discs).
- Checked numerically (`chk.py`): a uniform disc of diameter D has an LSF sigma of D/4.00 (D = 1, 3, 6). So `log2 s` sits 2 octaves below `log2 D` for the same blur.
- Gemini found this itself (`notes/DIAGNOSTIC_CASES.md`, Case 3: "a 4x / 2.0 octave error"). merged21 (never committed) applied `d = 4 sigma` only above a threshold. That made a cliff, so merged23 dropped the conversion altogether (`docs/2026-10-22-session-work-report.md`, section 1.2). The right fix was a calibration, not removal.
- Calibration check on our data (`cal.py`):
  - Data: 700 frames in 54 H and C stacks; u_geo is **human-derived**; x_E comes from the frozen 2026-10-18 scores, a shrunk proxy for `ew_s`.
  - Fit: log2 s = 0.582 + 0.132 u_geo. The slope is 0.13, where 1.0 is expected if s tracked the disc.
  - Median s by u_geo band: D 1.4-2 px: 1.33 px; D 2-3 px: 1.52; D 3-6 px: 1.91; D > 6 px: 2.29.
  - Under the merged24 rule (Ln 1, f/2.8, se 0), the 530 frames with D > 6 px read sharp 53, likely 188, soft 187, very soft 102. The 75 frames at D 3-6 px read sharp 16, likely 35, soft 16, very soft 8.
  - This agrees with the record: x_E does not track the best frame's absolute blur across 26 stacks (Spearman with min u_geo -0.08; `notes/eagle/KNOWLEDGE.md:1529`).
- Synthetic, merged24 code (`chk.py`, one-frame `explain`, f/2.8, Ln 1.51), S by edge sigma:

  | s (px) | 0.5 | 0.9 | 1.25 | 1.75 | 2.5 | 3.5 |
  |---|---|---|---|---|---|---|
  | S | 100 | 100 | 82 | 58 | 41 | 29 |

  Very soft (S < 28) needs s > 3.2 px at Ln 0, an equal-disc diameter near 13 px. At sn_ref 12, s = 3.5 px still reads *soft*.
- Case 3 passes only by routing: R52_0805 has `fa_tiles == 0`, so it falls back to stage B (`field/merged.py:766-786`). The same s = 1.372 px with one tile gives S of about 71-74 (likely or sharp; the case note itself computed 70.4 for merged19).

### F2 (critical). The validation that "shows 0 flips" cannot see any of these changes

- The order-stability table (now a rule, `docs/RULES.md:69-78`, `../AGENTS.md:16-25`) is computed from `magpie-data/_scratch/refit-2026-10-18/val/scores.json` (`docs/2026-10-22-session-work-report.md`, section 2).
- That file is version `ps2|t21|merged11z|g15|rgd7`, frozen on 2026-10-18. Its frames carry fa_p, fa_tile75, es_n50, lum_*, x_E, rb_sn, gd_z, bl_rel. They have **no** sn_ref, tdf, tdm, ew_s, ew_se, ew_state, fa_tiles, airy or box_mb (checked).
- So the merged17-24 S path (it needs `ew_state`), the Wiener change (it needs a re-decode), the sharplib grids (they need a re-measure), the STAGE_A tdf/tdm refit and the motion cap are all invisible to it. "0 flips" holds by construction.
- The table measures in-burst order, which comes from `u_hat` / `p_blur3` (`field/merged.py:734-736`). S does not enter it at all.
- The baseline 73.68 % is a merged11z-era number. merged14 held out was 80.3 % (`docs/STATUS.md:3`).
- No level or S change in this range was tested against the human N grades or the u_geo stacks, the only absolute labels.

### F3 (high). The refit and CADG claims are in-sample or oracle results, on labels dominated by machine orders

- 1415a70: the commit says "Overall held-out gain +1.4 % [+1.0, +1.7] ... via single_frame_eval.py". That script scores `STAGE_A_NEW = merged.STAGE_A`, the final full-data fit, on the same fdb + H + C + R pairs: in-sample, no leave-one-scene-out (`analysis-scripts/ssde/single_frame_eval.py:34`, `:104-112`).
  - The cross-fit in `refit_ssde.py` is 5-fold by burst, not by scene (`analysis-scripts/ssde/refit_ssde.py:105-118`). Its lambda grid is 0.5-10 (`:93`); the shipped lambda 11 is outside it.
- 9750935: `cadg_eval.py` gates on the set name, `is_field = it['src'] in ('R','P','V1','V2')` (`analysis-scripts/ssde/cadg_eval.py:115-119`). That is an oracle, and "0.0 % on R, P, V" is a tautology.
  - `cadg_reg_eval.py` sets `max_reg = 0.0` for every focusdb burst "by definition" (`analysis-scripts/ssde/cadg_reg_eval.py:96-99`) and sweeps the threshold over 8/10/12/15 on the evaluation data (`:120`).
  - The record says focusdb bursts are mostly hand-held: fewer than 75 % of frames register in 217 of 406 bursts (`notes/eagle/KNOWLEDGE.md`, 5bd).
  - The static weights B were fitted on fdb + H + C, the same pairs.
- Label provenance: 45,104 of the 47,556 "human ground-truth pairs" are focusdb verdict rows expanded to all n(n-1)/2 pairs of one order (`analysis-scripts/fusion_tdm/refit_tdm.py:185-191`).
  - A verdict row is the owner choosing between the Burst Octaves order and the Fusion order, then moving frames (`field/pairs.py:167-175`).
  - These are owner-endorsed machine orders, not picks. Where the owner chose `bl`, the pairs inherit Burst Octaves' order, so a refit toward them moves the Fusion Score toward Burst Octaves, a burst measure.
  - Long bursts dominate: 30 frames give 435 pairs.
- CADG is live only in Pair Rating (`field/pairscore.py:265-293`). The viewer's `rawgate` never passes `max_reg`, so the two pages score with different weights.
- `STAGE_A_STATIC` keeps the pre-refit tile75 weights (`field/merged.py:291`, `:294`), so CADG blends old static weights with new field weights.

### F4 (high). Hidden credits that grow with noise or box size

- **se discount** (`field/merged.py:780-783`). `ew_se` is the jackknife standard error of log2 s across 16 x 16 blocks (`field/rawedge.py:19`). It falls as 1/sqrt(blocks) and rises with noise.
  - Using it to shrink s rewards small, noisy boxes: s = 1.6 px at sn 6 goes from S 63.8 to 68.4 / 78.5 / 90.2 at se 0.1 / 0.3 / 0.5 (`chk.py`).
  - It does not isolate the sharpest component of a heterogeneous box. A big mixed box has a small se. A sharp part needs a per-block low quantile of s, not mean minus se.
  - It is the "fixed credit" the owner ruled out.
- **Wiener attenuation** (`field/rawgate.py:338-343`): k = max(0.35, 1.70 / sn_ref) above sn_ref 1.70.
  - That threshold is exactly the regime where the RAW Box (not the JPEG box) feeds the score (`field/merged.py:236`).
  - Less shrink leaves more noise in the finest level, so the gradient readings fa_p, fa_tile75 and es_n50 rise with ISO on soft and sharp frames alike.
  - MAIN mu/sd (`field/merged.py:246-256`) and the Lx_ weights were fitted at k = 1, and there was no refit.
  - The owner asked whether to ramp the Wiener strength "up as noise goes up" (session log). The commit ramped it down.
- **BETA Ln in the limit** (pre-existing, `notes/eagle/KNOWLEDGE.md:1537`, 0.12 [0.04, 0.21]): with the raw-sigma anchor, a noisier frame reaches S 100 at a larger s.

### F5 (high). The Fusion Score is still not one-shot, and S is decoupled from the ranking

- Frames without an "in-focus edge" get `u_one = u_hat` (`field/merged.py:785-786`). That `u_hat` carries the burst-centred C (`centre()`, `:716`, `:727-728`) and the burst medians `Zb` and `les0` (`:732-734`).
- `p_blur3` and `mg_rank` rank on `u_hat` (`:735-736`). CADG gates on burst registration (`:306-312`, `:719`).
- The module docstring still describes the burst-anchored u_abs and the hypot limit (`field/merged.py:19-37`).
- For edge frames S depends only on ew_s, ew_se, airy and Ln; `l_lens` is always 0 because nothing writes it (`field/rawgate.py:785-786`), and it cancels anyway. fa_p, fa_tile75, tdf, tdm and les have no effect on S.
  - Two frames with the same edge and different detail: S 85.1 and 85.1, p_blur3 0.447 and 0.079 (`chk.py`).
  - So the level and the in-burst rank can disagree, and pair agreement on the rank says nothing about S.
  - S saturates at 100 for every s <= 0.9 x 2^(0.12 Ln). Case 2 (both frames at 100) is that saturation.
- `has_in_focus_edge` (`field/merged.py:766-775`) is true whenever the state is edge or texture and there is any tile, or `fa_tile75 > 0` (always, when it is present). It is not an in-focus test.

### F6 (medium). Rules that exist to pass one named case

| Rule | Location | Case | Constants |
|---|---|---|---|
| x_E weight +0.05, in both weight sets | `field/merged.py:276`, `:292` | Case 1 | +2 of 1478 pairs, on the stale file of F2 |
| Floor arbitration ramp | `field/merged.py:554-583` | Case 2 | `xe >= 1.0`, `/0.32`, `0.35`, `0.15`, `(z2 - 0.80)/0.46`, `(log2 cut + 3)/0.5`, `sn <= 5.0` |
| se discount | `field/merged.py:780-783` | Case 8 | cap 0.5 |
| `fa_tiles == 0` routing to stage B | `field/merged.py:766-786` | Case 3 | |
| Blur Meter line rules | `field/blurmeter.py:308`, `:324`, `:327` | Case 9 | `lc 1.05 / la 2.2`, coherence 0.85 / 1.20 / 0.70 |
| Motion detector | `field/merged.py:442`, `:459`, `:465`, `:800-806` | one motion pair | 0.20, 0.135, 30 px, penalty 0.25 / 15 / 45 |

- Not one of these constants is fitted. The nine cases are human verdicts but only nine frames, and the edge-case table (`docs/RULES.md:80-92`) promotes them to acceptance criteria above the pair protocol.
- The table's own numbers disagree: Case 1 is s = 0.40 there and 0.486 in the session report.

### F7 (medium). Motion

- The graded penalty multiplies an already capped S by up to 0.75 (`field/merged.py:806-807`). S 56.7 drops to 42.5, which is *soft* (`chk.py`). That breaks the owner's "cap at Probably sharp, not lower".
- The fastframe fallback (`field/fastframe.py:299-328`) maps a unitless steepness ratio to "px" by `15 + (ratio - 1.25)/0.35 x 45` and writes `blur_px` into the row. `motion_smear` then tests `blur_px >= 30` (`field/merged.py:465`): the same anisotropy detector counted twice, with an invented px unit.
  - `box_es_dirs` (0.135) are steepnesses of the box grey and depend on the tone and the JPEG pipeline.
- Blur Meter is on by default (`af_viewer.py:2113`). `docs/STATUS.md:76` and `docs/viewer/ALGORITHMS.md:121` still say off.
- f987a62 drops sharp static tiles (`field/blurmeter.py:308`), the ones that carry "no motion". The frame median (TOP_Q 0.5) then comes from the rest, a selection bias.
- 77ea12c's coherence rule (`:324`) drops tiles with sharp transverse width and coherent gradients. A linearly smeared texture has exactly that signature.

### F8 (medium). Inputs changed with no refit, and units

- **contam 0.85 for RAW Edge Width** (`field/rawgate.py:530`). own_ok requires 0.97 because texture below it inflates the slope a (`field/framenoise.py:35-36`, `:50`). Relaxing it was not studied. More frames now get an x_E, and a missing x_E used to sit at the median.
- **lum_z2 into the x_E slot** (`field/merged.py:571-572`): a detection SNR (contrast times area), not a width. The record: RAW Detail is U-shaped or anti-monotone over sweeps (`notes/eagle/KNOWLEDGE.md:1580`, `:1635-1636`).
- **`max(D_PIX, airy)` replaced `hypot`** (`field/merged.py:640`). Independent blurs add roughly in quadrature. Quadrature already makes diffraction negligible below the DLA and dominant above it.
  - That is what the owner asked for, with no kink. With `max`, f/4 and f/2.8 give the same limit on the R5 Mark II (airy 0.61 px at f/2.8, 0.87 px at f/4 are both under 0.9). With hypot they differ by 0.14 octave.
  - `dla_fnum` (`:521-524`) is defined and never called. The f/4.1 it would return on 4.39 um is not the f/5.6 rule of thumb, because D_PIX is a fitted floor, not the pixel pitch.
- **sharplib a93b1e7** pools tiles over n_grid offsets (`../sharplib/src/kernels_impl.inl:1426-1466`).
  - `fa_tiles` and `edge_px` scale with n_grid (overlapping tiles counted again). `fa_tile75` shifts.
  - `cppmodel.MODEL_V` (`lib3g16f`) and `focus_abs.MODEL_V` (`fa4h`) were not bumped, although `focus_abs.p_sharp(fa_tile75, ...)` feeds the subject veto (`field/cppmodel.py:344`).
  - The `CACHE_V` c22 bump a minute later does not name it, and a cache key does not include the library build.
  - Inferred (not run): the 75th percentile is taken over all tiles, so pooling grids does not change which region is read. The owner's "picks a corner with almost no edges" is not addressed physically.

### F9 (low). Hygiene

- `tools/check_diagnostic_cases.py:31-34` hard-codes absolute paths with the owner's user name (`docs/RULES.md`, Code: no absolute paths, no personal data).
- The co-author trailer is `user <user@example.com>` (77ea12c).
- Notes claim "Labels: **human** ... No agent label CSVs read" but evaluate on verdict-expanded machine orders (F3).
- `docs/2026-10-22-session-work-report.md` is an agent report in `docs/`, against the docs rule; a duplicate is in `notes/`.
- The RULES.md and AGENTS.md "Ground Truth" tables encode the stale baseline of F2.
- Q3 (camera tables): no new explicit body or lens table. Implicit body dependence:
  - `sn <= 5.0` (sn_ref units; roughly body-neutral by design);
  - `box_es_dirs < 0.135` (box-grey steepness: tone and JPEG dependent);
  - `D_PIX` 0.9 sensor px (pre-existing) is pitch-invariant only for bodies with an OLPF of similar strength;
  - the rawedge prior MU0 / TAU0 was fitted on the retired 854 set (`field/rawedge.py:53`, pre-existing).

## 3. Version constants and docs (questions 4 and 5)

Mismatches:

| Where | Says | Should be |
|---|---|---|
| 1415a70 | `MODEL_V` stays `merged16` while STAGE_A changes | bump (merged16b) |
| `merged21`, `merged22` | named in DIAGNOSTIC_CASES and the session report as shipped | never committed: MODEL_V jumped merged20 to merged23 |
| `docs/STATUS.md:38` | `merged19` | `merged24` |
| `docs/STATUS.md:24` | "anchors the burst's best frame ... adds the in-burst differences", "sqrt(0.9^2 + a^2)" | per-frame, `max` |
| `docs/STATUS.md:3`, `:22` | merged14 / merged14n as the model | merged24 |
| `docs/STATUS.md:76` | Blur Meter off by default | on (`af_viewer.py:2113`) |
| `docs/viewer/ALGORITHMS.md:45` | Fusion Score `MODEL_V` `merged14` | merged24 |
| `docs/viewer/ALGORITHMS.md:46` | Sharpness Score `merged19`, burst-anchored text, `min` clamp | merged23/24 math |
| `docs/viewer/ALGORITHMS.md:121` | Blur Meter off by default | on |
| `docs/viewer/ALGORITHMS.md:404` | Box Shrink k 1 | k = max(0.35, 1.70/sn_ref) above 1.70 |
| 2e491e8 | new row columns (`blur_*` from fastframe) with no `CACHE_V` bump | c23 came later (61a4b90) for blurmeter |
| 2c17c06 | S changes (edge-path routing) | no MODEL_V bump |
| 9750935 | pairscore `logit_crop` values change | `SCORE_V` ps9 unchanged (layout-only constant, arguably fine) |
| sharplib a93b1e7 | box values change | no `cppmodel.MODEL_V` / `focus_abs.MODEL_V` bump |
| sharplib 572c809 | the C API copies merged16 | stale against merged24, not marked |
| `field/merged.py:19-37` | docstring describes merged13/14 | |

Undocumented in `docs/viewer/ALGORITHMS.md` (it got 2 changed lines in 8 model versions):
- the STAGE_A refit (1415a70);
- CADG / `STAGE_A_STATIC` / `max_reg` in Pair Rating;
- the lum_z2 fallback into x_E;
- the floor-arbitration ramp (lum_z2, raw_cut in `_box_z`);
- `has_in_focus_edge` routing and the `fa_tiles` input;
- the per-frame edge-sigma S and the se discount;
- removal of the burst anchor;
- `max` in place of hypot; `l_lens`;
- the motion cap, the graded penalty and its thresholds;
- the fastframe motion fallback and the fabricated `blur_px`;
- Blur Meter on by default and the line rejections;
- Wiener attenuation;
- the contam 0.85 gate for RAW Edge Width;
- Box Edges overlapping grids (sharplib);
- lum_z2 / lum_r2 back in the Library View and the on-demand backfill (06d1b54, 0c352ad), while the docs say RAW Detail is retired.

## 4. Question 6: does it fix "skin reads far too soft" physically?

No.
- **What moved the numbers.** The higher scores come mainly from F1: S anchored on raw edge sigma against disc-diameter limits, about 2 octaves (4x) lenient. Then the se credit (up to 0.5 octave) and the Wiener credit (noise into box readings) add to it.
- **Soft frames rise too.** These mechanisms raise genuinely soft frames by the same factor. On the stacks, 45 % of frames more than 6 px off focus read sharp or likely, and only 19 % very soft (F1). Very soft is nearly unreachable for any frame with an edge reading.
- **Why skin read soft in the first place.**
  - Skin has few strong gradients. Box Edges and Detail SNR are contrast-scaled, so they read low on an in-focus face.
  - x_E is shrunk toward a prior fitted on birds (`MU0` 1.29 px).
  - The physical cure is a width reading that does not scale with contrast, read where the edges are. RAW Edge Width is such a reading (the owner's "GOAT"), but only once its sigma is put on the same scale as the limit by a calibration on u_geo.
  - Box Edges' corner choice is not touched by a93b1e7 (F8).
- **Cases 1, 5, 7, 8.** They pass because of the scale error, not physics. Case 7's s = 1.248 px at f/5 is a disc of about 5 px against an Airy disc of 1.09 px.

## 5. What a one-shot Fusion Score needs

| Part | Status today | Action |
|---|---|---|
| fa_p, fa_tile75, x_E / ew_s, es_n50 (les), tdf, tdm, sn_ref (Ln), airy | single-frame readings, z by fixed MAIN constants | keep as inputs |
| Stage A `C = sum w (phi - burst median)` (`merged.py:716-728`) | burst-centred | replace by `sum w phi(own)`. Inside one burst the ordering is identical (the median cancels in every pair difference), so the pair agreement of stage A carries over. |
| Stage B burst medians `Zb`, `les0` (`:732-734`) | burst-relative absolute level | replace by own z. The first merged12 draft did this with the old cross-burst weights and scrambled the order (H 69.5, R 70.0 vs 93.2 / 74.1, `merged.py` docstring). So the within-burst and absolute weights must be fitted **jointly**, not glued. |
| `max_reg` / CADG / `STAGE_A_STATIC` | burst registration | remove from the score; advisory at most |
| `u_sb` fallback for non-edge frames (`:785-786`) | burst-relative | goes away with the joint one-shot u |
| p_blur3 / mg_rank | rank on burst-relative u_hat | rank on the one-shot u (rank inside a burst is a display, not a term) |
| Green Detail, Burst Octaves | advisories already | keep as advisories |
| Edge-sigma S path | one-shot but mis-scaled, plus credits | either drop it and let the joint u give S, or map log2 s to u with a calibration fitted on u_geo (intercept and slope, LOSO by stack), no se term |
| Limit | `max(D_PIX, airy) + BETA Ln` | `log2 hypot(F, airy) + BETA Ln` on the **same** scale as u. F and BETA are refitted with the new u (F is the in-focus floor of the stacks, BETA the slope on the black-strip noise). Lens quality becomes a separate F per lens only when there are data, as a documented switch, never a constant. |

Fit and test:
- **Fit.** One numpy ridge model of u from own readings, two kinds of rows:
  1. in-burst pair-logistic rows on the owner's picks H, C, P, R. Leave focusdb verdict expansions out, or give each burst one row per adjacent rank;
  2. absolute rows: u_geo of the H/C stacks (human-derived), and N grades as an ordinal check.
- Leave-one-scene-out; scene-level bootstrap 95 % CI; per set and ISO band (< 1600, 1600-5000, >= 6400); row counts.
- **Report** (all paired against merged14n on the same pairs):
  - pair agreement;
  - level accuracy and sharp-vs-rest AUC on N (**human**);
  - cross-stack Spearman of the best frame's S with min u_geo;
  - the share of D > 6 px stack frames at very soft (today 19 %);
  - park level shares against the owner's 5 / 15 / 35 / 45.
- **Candidate absolute reading.** The spectral cutoff `raw_cut` (Spearman +0.88 with u_geo, monotone on 26 of 26 stacks, `notes/eagle/KNOWLEDGE.md:1639`) is the best single-frame absolute reading on record. The edge sigma is not (slope 0.13, F1).
- **Kill rules.**
  - Any set or ISO band with a paired CI entirely below 0 against merged14n on pairs.
  - N sharp AUC below 0.74.
  - More than 10 % of D > 6 px frames at sharp or likely.

## 6. What to revert, keep, re-test

Revert (or switch off by default until tested):
- the raw-sigma S path and the se discount (F1, F4), and the `max` limit back to hypot;
- the merged20 ramp; the x_E +0.05; the lum_z2 fallback;
- Wiener attenuation (keep it as a study switch);
- the graded motion penalty (keep the cap);
- the fastframe `blur_px` fabrication;
- CADG in pairscore;
- the two Blur Meter line rules, until a static/moving tile test;
- the Blur Meter default to on, unless the owner chose it.

Mark stale:
- sharplib `fusion.cpp` (572c809).

Move to notes:
- the RULES/AGENTS "Ground Truth" tables (agent material in `docs/`, stale baseline). Replace the order-stability rule with the existing protocol (`docs/RULES.md`, Evaluation).

Keep:
- per-frame S with no burst anchor (owner rule);
- `has_edge_reading` for the no-edge cap (re-test);
- the motion cap at likely;
- MIN_TILES;
- the `fa_tiles` forwarding fix;
- the separation of limit terms as a design, with hypot and no constant `l_lens`.

Re-test:
- 1415a70 weights with LOSO by scene on H, C, P, R only;
- contam 0.85;
- sharplib grid pooling: refit MAIN mu/sd or revert;
- the nine diagnostic frames as a human sanity list, not as acceptance rules.

## 7. What is checked, derived, cited, guessed

- **Checked numerically:**
  - disc LSF sigma = D/4;
  - merged24 S as a function of s, Ln and se;
  - S and rank decoupled;
  - motion penalty below likely;
  - stack calibration of x_E against u_geo (x_E shrunk: a proxy for ew_s; frozen 10-18 readings on the 480 crops);
  - scores.json contents.
- **Derived:** quadrature versus `max`; the se behaviour (jackknife scaling); the coherence of linear smear.
- **Read from code:** every path:line above.
- **Inferred, not run:** a93b1e7 does not change the region read; the size of the Wiener-attenuation shift on box readings (needs a re-decode A/B, synthetic thin line plus noise at k 1 vs 0.35).

## 8. Knowledge base

Not edited: the brief allowed writing only this report. Proposed entry 5be for `notes/eagle/KNOWLEDGE.md`:

> Gemini sharpness commits 5659309..e9bc7a7 (eagle 2026-10-24; this note). Edge sigma s and the u scale: disc LSF sigma = D/4
> (numeric); on 700 H/C stack frames (54 stacks, u_geo human-derived, x_E shrunk proxy) log2 s = 0.58 + 0.13 u_geo; D > 6 px
> frames have median s 2.29 px. merged24 S = 100 x 2^-max(0, log2(max(0.9, airy, s 2^-se) / max(0.9, airy)) - 0.12 Ln) reads them
> sharp/likely/soft/very soft 10/35/35/19 %. The order-stability table (1478 pairs, 73.68 %) is the frozen merged11z score file
> without ew_*, tdf, tdm, sn_ref: blind to merged17-24. 1415a70 / CADG gains are in-sample or set-label oracle on 45k focusdb
> verdict-expanded pairs. Wiener k attenuation, the se discount and the raw-sigma anchor are credits that rise with noise.
