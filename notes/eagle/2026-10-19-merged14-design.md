# merged14: the Fusion Score without Green Detail and Burst Octaves (eagle, 2026-10-19)

Brief (magpie, for the owner): take Green Detail (`gd_z`) and Burst Octaves (`bl_rel`) out of the score (they stay as
advisories in Details), refit on the pair sets, recalibrate stage B, and test whether another box input fixes the low-ISO
end. Extra items: 1b (halve the U of RAW Detail `lum_r2post`) and the card's low-ISO sweeps as geometric stacks.

Labels, every table: pair picks are the owner's (**human**). `u_geo` of the 26 fit stacks is **human-derived** (picks plus
geometry). The stage-B target is the pair-fit u of the R frames (**human-derived**). The near-miss grades N are **human**.
The geometric u of the card sweeps is **agent-derived** (EXIF focus-distance tag and the thin-lens model; its focus point
c0 is the frame the owner's 12-frame window picks favour). Content Stability and the P content words are **agent**.

## 1. Verdict

| merge-bar item | result | pass |
|---|---|---|
| Refit clearly beats arm B held out | merged14 (held out, leave one scene out) vs B: **+18.7 [+14.0, +23.5]** (2381 pairs, 112 bursts); V, never fitted: +5.6 [-2.7, +13.9] (72 pairs) | **yes** |
| No ISO band worse than B | < 1600 +6.9 [+2.1, +11.5]; 1600-5000 +5.9 [+1.9, +10.8]; >= 6400 +25.3 [+18.9, +31.2]. Sub-band 3201-6399 -0.9 [-3.7, +2.9] (9 bursts). | **yes** (the sub-band is a tie) |
| Low-ISO input change: point gain, CI not all below 0 | JPEG box inputs below ISO 1600 vs the shipped shrink (both merged14, held out): **+2.3 [-0.8, +5.5]** (262 pairs); with V +3.9 [+0.7, +7.2]; sweeps (agent target) Spearman +0.007 [+0.001, +0.015] | **yes**, at ISO < 1600 only |
| (same) pruned decode | -4.2 [-7.9, -0.4] below 1600 | **no** (CI below 0) |
| (same) J5 alone | +1.9 [-1.4, +5.2] on pairs, but sweeps -0.103 [-0.213, -0.018], and J5 has no u_hat, so no score number | passes the pair bar; not recommended |
| Item 1b, the RAW Detail fold | folds the U (stack rho -0.18 -> +0.30..+0.45; sweeps -0.44 -> +0.38) but adds +1.2 [+0.1, +2.2] in-burst and -2.0 [-4.8, +0.8] cross-stack, and needs the retired RAW Detail back in the pass | **killed** (separate from the bar) |

The recommendation is merged14 = eight single-frame terms plus a new **Detail SNR** term pair taken from the Empty Target
reading that every row already stores (`raw_td`), fitted with 1/sqrt(pairs per burst) row weights. Below ISO 1600 the box
inputs come from the embedded JPEG box. **Dropping GD and BO with no replacement fails the bar:** the plain eight-term
refit (sparrow's arm C, now with all 44 R bursts) is only +3.3 [-1.6, +8.2] over B, and -9.0 on C.

The cost the owner accepts, merged14 vs the shipped merged13 (A is in-sample on H, C, P and R): all -6.0 [-7.9, -3.9];
H -10.5 [-13.1, -7.7]; C -2.2 [-4.0, -0.3]; P -2.1; R -2.1 [-4.6, +0.5]; ISO >= 6400 -8.8. On V (never fitted) merged14 is
+5.6 [-1.5, +12.2] over A.

**What changed against sparrow's spike: the R set is back.** The park raws are not lost. They are on the offload SSD
(`<offload>/r52/r52-raws-offload/shoots/{park1,park30sep}`, KNOWLEDGE 5ak). All 44 R bursts score with scoped roots
(`R=<offload>/shoots/park1`, `R=<offload>/shoots`, `R=<raws>/shoots`). That gives 903 R pairs and 285 stage-B rows in 38
bursts. The 11-term refit check on these rows reproduces the shipped weights' shape (xrel +2.68, bl +2.19, les +1.48)
and their held-out agreement (A_ho 85.5 vs A 86.3).

## 2. Data and protocol

- Pair picks (copies in scratch): H `pairs-hiiso-state4`, C `pairs-card1017-state` (fresh copy: 52 more rows than the
  2026-10-18 copy, a rerate of b118), P `pairs-afpulse-state`, R picks-5 (the 2026-10-18 copy), V1 / V2 the validation
  set (`pairs-val*-state`, 20 bursts rated, eval only). Read rules and exclusions from `validate.read_picks`.
- Cache: 2026-10-19-m14-score.py runs `track.measure` on each judged 480 px crop, as `pairscore.score_burst` does. It
  keeps the RAW Box inputs, the JPEG box readings, the RAW Detail sums, a radial G1 x G2 cross spectrum, `raw_td`, GD, BO
  and the noise line. The scored bursts are H 21, C 38, P 9, R 44, V 20, plus 26 card sweeps. The arm A re-implementation
  reproduces `merged.burst_explain` to 4e-14 with 0 level mismatches.
- Fit: stage A is a pairwise ridge logistic (lambda 1) on standardised differences of the burst-centred terms. Stage B is
  least squares of the pair-fit u on [1, Ln, C, med z_tile75, med z_x_E] over the R frames with se < 1. Held out means
  leave one scene out (H 6 scenes, C 9 groups, P ruler / cage / one per field burst, R one per burst): stage A and stage
  B are refit without the scene. V is scored with the all-rows fit.
- Agreement: lower u_hat = sharper. A tie or a missing score gives no verdict. Burst bootstrap, 2000 draws, paired on
  the pairs both arms order. Cross-stack: score S against u_geo, frames of different stacks with |du| >= 0.5, stack
  bootstrap.

## 3. Stage A: the term set

Held out, all fit sets (2381 pairs, 112 bursts), paired vs B. Rows weighted per pair unless "sqrt":

| term set | all | H | C | P | R | V | < 1600 | 1600-3200 | 3201-6399 | >= 6400 | cross-stack all |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A shipped (in-sample) | 86.3 | 93.4 | 93.2 | 97.9 | 74.5 | 65.3 | 88.2 | 87.0 | 74.4 | 87.5 | 85.8 |
| B zeroed | 61.6 | 48.9 | 87.3 | 76.6 | 67.2 | 65.3 | 80.2 | 77.2 | 73.5 | 53.4 | 57.9 |
| A_ho, 11-term refit | 85.5 | 92.3 | 93.2 | 97.9 | 73.6 | 62.5 | 85.5 | 87.6 | 74.9 | 86.5 | 85.0 |
| T8 (8 terms, = arm C) | 64.9 (+3.3 [-1.6, +8.2]) | 57.4 | 78.3 (-9.0) | 87.2 | 68.1 | 66.7 | 81.7 | 83.2 | 76.7 | 56.4 | 51.7 |
| T8 + z2 | 70.7 (+9.1) | 65.3 | 82.4 | 85.1 | 72.4 | 75.0 | 87.4 | 83.2 | 76.7 | 64.2 | 61.1 |
| T8 + xs (own cross spectrum) | 77.7 (+16.1) | 80.6 | 88.5 | 93.6 | 69.5 | 66.7 | 83.6 | 85.0 | 72.6 | 75.9 | 79.1 |
| **T8 + td** | 79.6 (+18.0 [+13.1, +23.0]) | 82.6 | 89.5 | 100.0 | 71.3 | 62.5 | 85.5 | 86.7 | 73.0 | 77.9 | 81.3 |
| T8 + td, three bands, sqrt | 82.7 (+21.0) | 90.3 | 91.6 | 95.7 | 69.4 | 59.7 | 85.5 | 84.4 | **69.3 (-4.2)** | 83.6 | 83.4 |
| T8 + td + z2 | 80.4 (+18.8) | 82.6 | 89.5 | 97.9 | 73.5 | 72.2 | 87.4 | 86.7 | 74.0 | 78.7 | 80.0 |
| **T8 + td, sqrt weights** | 80.1 (+18.4 [+13.6, +23.4]) | 82.9 | **91.6 (+4.3 [+1.1, +8.0])** | 97.9 | 71.4 | 62.5 | 84.7 | 87.0 | 72.6 | 78.8 | 81.1 |
| T8 + td + cutoff, sqrt | 79.8 | 82.7 | 90.7 | 97.9 | 71.4 | 62.5 | 84.7 | 86.4 | 72.6 | 78.5 | 80.8 |

T8 = `z_fa_p`, `z_fa_tile75`, `z_x_E`, their Ln interactions, `les`, `Lx_les`. Why each choice:

- **T8 alone is not enough.** Without a detail-energy term the ranking falls back to the box steepness readings. They are
  near chance at ISO >= 6400 (56 %) and cross-stack. The fit then pushes `les` to +7.8 and loses C.
- **td (Detail SNR, proposed name).** This is the detection SNR of the structure G1 and G2 share in the mid
  [0.03, 0.08) and fine [0.08, 0.25] cycles per sensor px bands. It comes from the Empty Target reading. It is a
  single-frame reading: no registration, no reference frame. Inside a burst it does most of what Green Detail did (an
  energy of the shared green detail against the noise model) without reading another frame. It beats my own binned cross
  spectrum (xs) and costs the runtime nothing new: `raw_td` is stored on every row since c18.
- **The coarse band (td3)** wins H, but loses the 3201-6399 sub-band (-4.2 [-9.3, +1.6], CI touching 0 in the sqrt run,
  -7.4 [-11.4, -2.6] in the pair-weighted run). On the park tables it puts 37-39 % of frames at very soft. Rejected.
- **z2** (`lum_z2_log10`) on top of td: +0.8 overall, V +6.9 [-3.5, +18.0] over B. It needs the retired RAW Detail sums
  back in the analysis pass. Not worth a pass change now; it is the first candidate if V grows and confirms.
- **sqrt row weights** (1 / sqrt(pairs of the burst)): H holds 1108 of the 2381 pairs. Per-pair weights let H set the
  weights; sqrt gives C +2.1 and costs nothing elsewhere.
- **Weights into the single-frame terms and `lum_z2_log10`:** every merged14 term is single-frame. z2 is tested above.

## 4. Stage B, the absolute score and the levels

Stage B refit on the 285 R frames (38 bursts) with the merged14 stage A. LOBO residual sd 0.7191 (K 2.522), LOBO
Spearman 0.685 (merged12n's sn_ref refit 0.658, KNOWLEDGE 5ah; 11-term refit here 0.669). Within-burst calibration on the R crops: slope of u on
u_hat 0.932 (283 frames).

Level shares (sharp / likely / soft / very soft %) on the park AF-box tables, 7958 frames in 507 bursts, no labels. The
owner expects about 30 / 41 / 14 / 15.

| arm | all | ISO < 1600 | 1600-5000 | >= 6400 | N (human): AUC sharp vs rest; Sharp-level BA; human-sharp frames at very soft |
|---|---|---|---|---|---|
| A shipped | 29.8 / 41.2 / 13.6 / 15.3 | 26.4 / 34.5 / 10.9 / 28.3 | 26.7 / 44.6 / 13.2 / 15.5 | 35.8 / 38.4 / 15.4 / 10.4 | 0.765; 0.704; 1 of 129 |
| B zeroed | 44.4 / 47.2 / 6.6 / 1.9 | | | | 0.617; 0.609; 0 |
| **merged14** | **31.6 / 27.5 / 16.4 / 24.5** | 33.8 / 20.5 / 16.1 / 29.6 | 28.0 / 27.7 / 17.1 / 27.2 | 36.3 / 29.6 / 15.4 / 18.7 | 0.757; 0.677; **11 of 129** |
| merged14, spread x 0.932 (option) | 33.0 / 28.3 / 16.3 / 22.3 | | | | 0.754; 0.680; 7 of 129 |
| merged14, spread x 0.8 (option) | 36.3 / 29.9 / 15.8 / 18.0 | | | | 0.747; 0.670; 2 of 129 |

- **Bands stay 74 / 45 / 28.** The shares are not absurd. Sharp is on target (31.6 %). Mass moves from likely to very
  soft (+9 points). Cross-stack against u_geo is 80.7 [73.5, 87.5] (A 85.8, B 57.9).
- **The weak spot: field AF boxes.** On the near-miss grades (AF-box proxy, 7 bursts), 11 of the 129 frames the owner
  graded sharp land at very soft (A: 1). The Detail SNR swings when the subject moves inside a fixed AF box. On the
  registered R crops the spread is calibrated (slope 0.93). An optional spread factor gamma on the level stage only,
  u_abs = u_one + gamma (u_hat - u_hat_best), leaves the ranking alone: gamma 0.8 gives 36 / 30 / 16 / 18 and 2 of 129. I
  do not recommend shipping it before the validation pairs grow: it is tuned on 7 bursts. The owner's call.
- **Weaker because of what R cannot give:** R is back, so stage B has its 285 rows. What stays weak is the absolute stage
  on AF boxes (N is 7 bursts), and cross-stack at ISO <= 3200 (3 stacks, all ISO >= 2000). The card sweeps fill the low
  end with an agent-derived target. The best frame's e (model) minus e (geometric) has median +0.09 log2 over 26 sweeps
  (+0.06 with the JPEG input), so the anchor holds at low ISO. The best frame is the geometric focus frame (D 0 px) on the
  median sweep (p90 9 px).

## 5. The low-ISO box input

All arms are merged14 terms, refit held out with that input. Paired against the shipped shrink input on the same pairs.
Pairs are **human**; the sweep columns are **agent-derived**.

| input below the cut | pairs ISO < 1600 (fit sets, 262) | + V (311) | V alone (49) | pairs ISO 1600-3200 (346) | sweeps Spearman ISO < 1600 (17), minus shrink | sweeps 1600-3200 (9) |
|---|---|---|---|---|---|---|
| a) shrink (shipped) | 84.7 [77.9, 91.4] | 81.0 | 61.2 | 87.0 | +0.929 [+0.883, +0.962] | +0.883 |
| b) pruned decode, cut 1600 | -4.2 [-7.9, -0.4] | -4.2 [-7.9, -0.3] | -4.1 | +0.6 | -0.006 [-0.030, +0.018] | +0.031 [-0.006, +0.078] |
| b) pruned decode, cut 3200 | -4.2 | -4.2 | -4.1 | -5.5 [-9.9, -1.8] | | |
| **c') JPEG box in the main model, cut 1600** | **+2.3 [-0.8, +5.5]** | **+3.9 [+0.7, +7.2]** | +12.2 [+2.7, +23.3] | +0.3 | **+0.007 [+0.001, +0.015]** | +0.021 [+0.003, +0.047] |
| c') JPEG box, cut 3200 | +2.7 | +4.2 | +12.2 | -1.7 [-4.9, +0.8] | | |
| c) J5 alone, cut 1600 | +1.9 [-1.4, +5.2] | +4.2 [+0.9, +7.7] | +16.3 | +0.0 | -0.103 [-0.213, -0.018] | -0.381 [-0.562, -0.225] |
| c) J5 alone, cut 3200 | +1.9 | +4.2 | +16.3 | -3.8 [-7.0, -0.9] | | |

Rule: **below ISO 1600 (EXIF ISO) the main model reads the JPEG box**. fa_p is the library p of the embedded JPEG box with
the Diffraction Correction (`cppmodel.lib_level`), fa_tile75 is `diffraction.tile75(row)` (JPEG), and es_n50 is
`lib_es_n50`. They are put on the RAW scale by the z-map below. Everything else stays RAW: sn_ref / Ln, x_E and td. At
1600-3200 the shipped shrink stays. The JPEG gain sits on the field bursts (R +5.1 [+0.7, +9.9], V +12.2). C (static
cards) is flat. The cross-stack rows have no stack below ISO 2000.

Why J5 alone is not the answer even though it passes the pair bar: it ranks the 12-frame windows (near focus) well and
the whole sweeps badly (Spearman 0.83 vs 0.93 below ISO 1600), and it has no u_hat. A J5 frame shows no score number.

## 6. Item 1b: halving the U of RAW Detail (`lum_r2post`)

The owner confirmed this is RAW Detail, not RAW Edge Width. Idea: a monotone single-frame side detector says whether a
frame is past the first defocus-disc zero of the fine band (d > 1.22 / 0.15 = 8 px), then r2post is gated to -3.0 or
reflected about -2.5 there.

Side detectors tested: z2 < log10 3; x_E < -0.5 / -1 / -1.5; and the **cross-spectrum cutoff**, the highest frequency up
to which the radial G1 x G2 cross spectrum stays at z >= 2, read from the frame alone (far when it is below 0.15 cycles
per sensor px).

| reading | 26 u_geo stacks (human-derived): median rho, stacks > 0.5 | far half: stacks with rho < 0 (the U) | 26 card sweeps (agent): mean rho, ISO < 1600 / all | far side D > 8 px |
|---|---|---|---|---|
| r2post | -0.18, 0 | 17 of 26 | -0.44 / -0.32 | -0.41 |
| z2 | +0.43, 12 | 8 | +0.84 / +0.80 | +0.69 |
| x_E | -0.21, 10 | 14 of 25 | +0.89 / +0.85 | +0.79 |
| **cutoff frequency** | **+0.88, 26** | **2** | | |
| r2post folded, cutoff gate | +0.30, 5 | 0 of 3 | +0.38 / +0.46 | +0.42 |
| r2post folded, cutoff reflect | +0.45, 12 | 8 | +0.38 / +0.47 | +0.38 |
| r2post folded, x_E -1.5 gate | +0.07, 7 | 11 of 21 | +0.42 / +0.41 | +0.27 |
| r2post folded, z2 gate | +0.11, 4 | 15 of 23 | -0.17 / +0.03 | -0.05 |

(rho of minus the reading against u: +1 is monotone.)

- **The fold works as geometry:** the cutoff fold turns r2post from anti-monotone into monotone on most stacks. It is
  still far weaker than its own side detector, and it inherits the posterior's pull to the prior.
- **Add-on to merged14 (held out):**
  - cutoff gate: +1.2 [+0.1, +2.2] overall; ISO < 1600 +3.1 [+0.4, +5.9]; V +8.3 [+0.0, +17.3]; cross-stack -2.0
    [-4.8, +0.8], and at ISO <= 3200 -3.5 [-4.8, -1.7];
  - unfolded r2post: +0.9 [+0.0, +1.9];
  - the other folds: -0.1..+1.0.
- **Kill:** the gain is about a point, the low-ISO cross-stack falls, and the fold needs the retired RAW Detail sums
  computed again in the analysis pass. This meets the kill criterion of the brief ("adds nothing over the term set
  without it", within noise). merged14 ships without it.
- **What survives is the cutoff frequency itself.** It is monotone in defocus on 26 of 26 human-derived stacks (median rho
  +0.88, better than every shipped reading; KNOWLEDGE 5ak found no reading that tracks the best frame across stacks). As a
  stage-A term it adds nothing over td (it is the same spectrum, read differently). It is the candidate single-frame
  reading for the absolute stage (open question 1 of the knowledge base). Not measured yet: across-stack placement of
  the best frame.

## 7. Advisory question: where do Green Detail and Burst Octaves earn their keep?

The owner's argument: a bird that moves in depth and flaps shares no static content across frames, so a registered
reference has nothing to compare. Test: Content Stability = median NCC of the registered JPEG crops (8 px blocks,
high-passed) against the burst median; static >= 0.9. Look at the P crops (agent): all 9 scored P bursts have static
content. Four are indoor ruler and cage targets, then a fence, a building facade, foliage, a perched pigeon (2 frames)
and a coot head (3 frames, a head turn). No flying bird. So **GD/BO's P contribution (+13.2 [+4.3, +21.9], A_ho vs T8)
comes entirely from static or perched content**; P cannot test the argument. On R and V (held-out 11-term GD/BO model A_ho
minus the eight-term T8):

| group | A_ho - T8 |
|---|---|
| R static (21 bursts) | +3.6 [+1.0, +6.8] |
| R moving (23) | +7.1 [+1.3, +12.9] |
| V static (8, never fitted) | +3.2 [+0.0, +9.5] |
| V moving (12, never fitted) | -9.8 [-23.5, +2.9] |

On R the burst terms help moving bursts too. But GD's W and BO's weights were fitted on R (KNOWLEDGE 5af), so R is
partly in-sample. On the never-fitted V moving bursts the sign turns negative (wide CI, 41 pairs). The owner's argument is
consistent with V. It is not settled. NCC also drops when an AF pulse defocuses a frame, so "moving" is mixed with
"defocused".

## 8. Constants for sparrow

```text
MODEL_V = 'merged14'
PHI = ('z_fa_p', 'z_fa_tile75', 'z_x_E', 'Lx_z_fa_p', 'Lx_z_fa_tile75', 'Lx_z_x_E',
       'les', 'Lx_les', 'tdf', 'Lx_tdf', 'tdm', 'Lx_tdm')            # 'Lx_' = times Ln
STAGE_A = (0.118275163344096, 0.9967567509197369, -0.01485877086193905,
           -0.14583832690149462, -0.32511711012482036, -0.03615350234809596,
           3.343913080160574, -1.7336143849902974,
           2.567441871868113, -0.5820573675910928, 2.967161409259038, -0.1198516829206174)
STAGE_B = (1.4704298903366864, 0.4354692920030345, -0.3684312233548974, 0.0,
           -0.3478517617387973, -0.2628011677007488, 0.0)            # b0, b_Ln, b_C, b_zp, b_zt, b_zx, b_les
K_SLOPE = 2.5222947846108834                                          # pi / (sqrt 3 * 0.7191068130896661)
MAIN (s0, lo, hi, z medians / mu / sd), D_PIX 0.9, BETA 0.12, BANDS (74, 45, 28), SN_MAX, J5, J5_CUTS: unchanged
JPEG_ISO_MAX = 1600     # EXIF ISO below this: box inputs from the embedded JPEG box (section 5)
```

- `tdf`, `tdm` (Detail SNR) of a frame come from its `raw_td` (`emptytarget.unpack`: S, nb, N, kappa, m) and its noise
  line var = a m + b: a = `raw_a_used` (in Pair Rating: the frame's noise line, as `pairscore` passes it), b = `raw_bg`:

  sigma2 = a * max(m, 0) + b; for band k in (mid, fine): SD_k = kappa * sigma2 * sqrt(nb_k) / N, z_k = S_k / SD_k;
  tdm = log10(max(z_mid, 0.3)), tdf = log10(max(z_fine, 0.3)).

  A missing `raw_td` or noise line gives NaN, which is centred to 0 like the other burst-relative terms. Worked example
  (C crop, `101EOSR5/R52_2434`, ISO 800): `raw_td` = `69353.83,4070.097,255.598,656,4400,45832,65536,1.15403,1178.94`,
  a 2.10562, b 100.652 -> z = 59532 / 1349.0 / 26.25, tdm 3.13001, tdf 1.41910.
- `les` = ln(es_n50) as now. `xrel`, `bl`, `Lx_bl` leave PHI. `gd_z` and `bl_rel` are still computed and shown, but enter
  nothing.
- Low-ISO input (ISO < 1600): fa_p = `cppmodel.lib_level(row)[0]`, fa_tile75 = `diffraction.tile75(row)` (the JPEG keys),
  es_n50 = `lib_es_n50`. The z of fa_p and fa_tile75 uses J5's own mu and sd: z = clip((x - mu_J5) / sd_J5, -6, 6), with
  (fa_p 0.555512697112649, 0.33875750185425996) and (fa_tile75 0.2491321812058849, 0.06118594969170665). A missing JPEG
  value takes the MAIN median fill, as today. This is identical to the prototype's map x -> mu_MAIN + sd_MAIN (x -
  mu_J5) / sd_J5. A frame with no RAW noise (no sn_ref) still goes to J5 as before.
- u_one, u_abs, e, S, the bands and the caps are unchanged in form. No spread factor (gamma 1).
- Versions:
  - `merged.MODEL_V` merged14.
  - `librows.REACH_V` merged14: rerun `analysis-scripts/pairval/term_reach.py`. The Green Detail and Burst Octaves rows
    leave the score bars, and a Detail SNR row joins them.
  - `track.VERSION` t27: a tracked box's score changes.
  - `pairscore.SCORE_V` ps9 if a `td` column is added to the stored pair scores (else the MODEL_V in its version string
    already re-keys them).
  - No `CACHE_V` or `GATE_V` bump: `raw_td`, `raw_a_used`, `raw_bg` and the `lib_*` JPEG features are already stored per
    row (c18 / g18). Only `merged_inputs` reads more of them. Magpie's call if RULES wants GATE_V for a `rawgate.py`
    change.
  - Docs: ALGORITHMS.md (Detail SNR *(proposed)*; GD and BO as advisories), STATUS.md (scoring chain and versions).
    STATUS still says track t25 while the code has t26.
- Acceptance check for the implementation: the pair cache with `analysis-scripts/pairval/validate.py` should give s_crop
  agreement within about 0.5 point of the merged14 column of `final` (section 1 numbers) on H, C, P, R. Expected ranking agreement, held
  out: 80.3 % all, H 82.9, C 91.0, P 95.7, R 72.4.

## 9. What is checked, derived, cited, guessed

- Checked numerically: every table here (protos below, on the scored copies); the runtime reproduction (4e-14); the
  Detail SNR worked example; the phase sign of my cross spectrum (real part large and positive, imaginary part
  noise-like).
- Derived: the disc-zero frequency 1.22 / d; why Im of the phase-corrected G1 x G2 spectrum is a noise-only estimate;
  why the sweep geometry gives D = |c - c0| (thin lens, c = f^2 / (N pitch d)).
- Cited: KNOWLEDGE 5af, 5ak, 5am, 5an for earlier numbers; `notes/2026-10-19-spike-no-gdbo.md` for arm A/B context.
- Guessed or untested: that the AF-box very-soft excess comes from subject motion inside the box (inferred from N and the
  R crop calibration); that the cutoff frequency places best frames across scenes.

## 10. Prototypes (PROTOTYPE, not runtime code)

- `notes/eagle/proto/2026-10-19-m14-score.py`: scores the pair crops and the card sweeps. Writes the RAW Box, JPEG box,
  RAW Detail sums, radial cross spectrum, `raw_td`, GD / BO and the noise line. `MAGPIE_RAW_BOX_SHRINK=0 --lite` is the
  pruned-decode run.
- `notes/eagle/proto/2026-10-19-m14-lib.py`: the two-stage model over any term list (checked against
  `merged.burst_explain`), the weighted pairwise fit and the bootstrap.
- `notes/eagle/proto/2026-10-19-m14-eval.py`: studies `main` (term sets, stage B, levels, N), `lowiso`, `fold` (item 1b),
  `sweeps`, `advisory`, `final` (the candidate and its constants). Environment: `M14_TERMS`, `M14_WEIGHT`
  (pair / sqrt / burst), `M14_SETS`, `M14_GAMMA`, `M14_JPG_CUT`, `M14_CLIP_TD`.
- `notes/eagle/proto/2026-10-19-m14-sweeps.py`: builds the card-sweep set, with c from the 0x4058 focus tag and c0 from
  the owner's window picks.
- `notes/eagle/proto/2026-10-19-m14-stability.py`: Content Stability and the contact sheets.

Rerun (scratch cleaned after this run): score with `--set NAME=picks.csv` and the scoped roots above (about 25 min on two
cores for all sets, plus 5 min for the sweeps), then `m14-eval.py --what final` with `M14_TERMS=T8+td M14_WEIGHT=sqrt`.
