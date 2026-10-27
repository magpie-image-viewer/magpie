# Own Render (option A) and the JPEG Box Switch: design and pre-registered spike

eagle, 2026-10-27. Owner decision (2026-10-27): "Go ahead with A, review if we can use JPEG for higher ISO values too, maybe if we
bake in some noise reduction like with the RAW layer..." A = crxfast renders its own grey (our own RAW development, known geometry) in
place of the embedded Canon JPEG box below Exposure Noise 1.70.

- Labels: the owner's pair picks (**human**): sets H, C, P (the 1478), L (lowiso-raw-2026-10-20, all ISO 100-1250), R, V1, V2;
  3435 decided pairs, 281 bursts.
- Everything else is agent measurement, recomputed from the RAWs at `ff16856` (merged32, level v3).
- Harness check: the runtime arm reproduces merged32's 1139.5/1478 on H/C/P exactly. My S grey equals the runtime `rb_es_q75_2p` and my
  JPEG crop equals `lib_es_q75_2p` bit for bit on the bench frames.
- Scripts (`notes/eagle/proto/`):
  - `2026-10-27-own-render.py`: the render design and its synthetic test;
  - `2026-10-27-or-extract.py`: pass 1, 214 s for 2136 frames on 12 processes;
  - `2026-10-27-or-eval.py`: the pair tables;
  - `2026-10-27-or-accept.py`: the acceptance frames.
- Outputs: `<magpie-data>/own-render/` (`full/frames.json`, `report-2026-10-27.md`, `accept-2706.out`).

## 1. Answer

1. **The Canon JPEG is no longer more accurate than the RAW Box below 1.70.** This holds on the current Box Edges (two-pass, the only
   box reading level v3 uses).
   - Box Edges alone, 1285 pairs / 189 bursts below 1.70: RAW Box minus JPEG is +0.8 [-1.1, +2.8] points.
   - Shown score S: the RAW Box everywhere minus the shipped switch is +0.1 [-1.4, +1.7].
   - The ablation finds nothing in the JPEG that helps. Everything but the tone (Canon NR, demosaic, sharpening, DCT): J - O +0.7
     [-1.1, +2.4]. The JPEG's own tone on our RAW against the Scoring Tone: O - S -1.5 [-3.4, +0.3]. Removing the clip: -0.1.
   - The old lead has gone. It was +2.3 [-0.8, +5.5] at merged14 on 262 fit-set pairs and +4.3 frozen (5aq). It came from the
     Scoring Tone clip on 11 bursts, under a model that also read fa_p and es_n50. The fresh low-ISO set had already shown S = J (+0.4,
     5bc).
2. **A as designed (a JPEG-like Anchored Exposure Tone on our render) works, but it adds nothing.**
   - Below 1.70 it passes the pre-registered non-inferiority rule against the JPEG: Ea - J +0.1 [-2.1, +2.4].
   - The plain RAW Box passes the same rule with a better point (+0.8 [-1.1, +2.8]).
   - At or above 1.70 Ea loses to the RAW Box: Box Edges -1.6 [-3.3, +0.1], S -1.3 [-2.7, -0.1]. It fails rule 2.
3. **The JPEG at higher noise: no.** At or above 1.70 the JPEG box is -0.9 [-2.7, +0.9] (Box Edges) and -0.7 [-2.7, +1.3] (S)
   against the RAW Box.
4. **More noise reduction: no.**
   - The RAW Box already has the RAW layer's NR (Box Shrink k 1), which is the "baked-in noise reduction" the owner asks for.
   - k 2 loses -3.8 [-6.8, -1.0] in S at or above 1.70 (-17 points in Box Edges at sn >= 6).
   - No shrink loses -6 to -7. Of the three, k 1 is best.
5. **Recommendation: retire the switch.** The RAW Box at every noise level is the own render that already exists: crxfast full decode,
   Box Shrink k 1, MHC demosaic, Scoring Tone, known geometry. Build no new tone.
   - The change is score-neutral within about ±1.5 points.
   - It removes the JPEG engine (body, picture style, lens-correction warp, 8-bit quantisation on dark frames, as on R52_2706), the
     tone-range reject rule and the two D1 split constants.
   - Cost: about -2 ms a frame (section 6).
6. **The one decision for the owner** is in section 8: retire the switch and accept 10 top-5 flips on H/C/P (+3 / -7), or keep it.

## 2. The problem

- What we estimate: within-burst blur order and level from Box Edges, `fa_tile75`. That is the Diffraction-Corrected two-pass q75 tile
  steepness of a uint8 grey of the target box (sharplib `sharp_measure_tiles`). In level v3 it enters only through its forward line;
  the JPEG source has its own offsets (`o_jpeg`, `o_jpeg1`, `field/levelv3.py:87-95`).
- What changes per arm: only the grey image. The box, the ISO argument, the library, the diffraction fix and every other level input
  (Spectral Cutoff, RAW Edge Width, Detail SNR, sn_ref, smear, Empty Target) stay the runtime's own.
- Observation model: grey = T(y) + q, where:
  - y is the linear camera-matrix luma (1.0 = white) of the shrunk mosaic;
  - T is the tone;
  - q is the 8-bit rounding.
  T is not linear, so it changes the tile steepness in two ways:
  - clip: T flattens one side of an edge, so the edge reads steeper;
  - curve slope: shadow noise and contrast are weighted differently.
  A JPEG-like curve is an S on absolute exposure. The Scoring Tone is the sRGB gamma after a window-median gain.

## 3. Design of the Own Render (prototype `2026-10-27-own-render.py`)

Pipeline. Every stage exists today; only the tone is new.

| Stage | Where it runs now | Unit |
|---|---|---|
| full CRX decode of the box window plus pad, black from the frame's Dark Strip | crxfast | DN |
| Box Shrink: Wiener gain on the finest 5/3 level, `clip(1 - k v / E3x3, 0, 1)`, v from the frame's noise line | crxfast `crxfast_shrink_hf` | DN |
| MHC demosaic, white balance, camera matrix to luma | focuskern `fk_luma_mhc_u16` | linear |
| tone to uint8 | sharplib `sharp_tone_m` (Scoring Tone) | grey |
| two-pass tile steepness | sharplib `sharp_measure_tiles` | 1/px |

- No sharpening: Canon Fine Detail is a blur core (5aq), and sharpening without NR doubles the noise (5f).
- Geometry: box px = sensor px minus the crop origin, with no warp. The box therefore sits on the AF coordinates' content even when
  in-camera Distortion Correction is on (a 17-55 px shift in the JPEG, 5aq). The owner shoots with corrections off, so no owner pair
  tests this; it is structural.
- Tones tested:
  - **Ea, Anchored Exposure Tone** (the A candidate, pre-registered): the Exposure Tone of `y * clamp(0.98 / p99.9(y), 1, 64)`. The
    Exposure Tone is `grey = 275 v / (v + 1)`, `v = (y / 0.1058)^1.10` (5aq, a label-free Canon fit).
    - It has a JPEG-like curve and never clips.
    - The lift makes it exposure-invariant below white. On these crops the median lift is 4.1 (2 stops), p90 9.5.
  - **E**: the same curve on absolute luma, with no lift. It depends on exposure.
  - **Hc**: the Scoring Tone with its gain capped so p99.9 <= 0.98 (`tone_m cap=True`). No clip.
  - **S**: the shipped Scoring Tone. 17.4 % of the frames below 1.70 have more than 10 % of the box at 255; 8.7 % above.
- Synthetic test (derived, then checked numerically; run the file). Edge of 0.012 against 0.45, Poisson-Gaussian noise.
  - The Scoring Tone clips 30 % of the window and reads the 10-90 rise as 1.48 / 2.55 / 3.73 px against the true 2.56 / 5.13 / 7.69.
  - E and Ea track the truth: 2.58 / 4.74 / 7.10 and 2.33 / 4.53 / 6.72.
  - Underexposed 6.5 stops: E keeps 18-19 grey levels in the box, as the camera JPEG does; Ea keeps 239-240.

Pre-registration (written into `2026-10-27-or-eval.py` before the full run was read):

- Primary: Box Edges alone, Ea - J on the pairs below 1.70. Ea replaces J when the 95 % lower bound is above -3 points and the point is
  at least -1 (the 5bc margin).
- Above 1.70: Ea replaces the Scoring Tone when the pooled point is at least 0 and no noise bin has its upper bound below 0.
- Bins by measured sn_ref (the pair mean), not ISO.
- Bootstrap unit: the burst, 2000 draws.
- Secondary: the shown S of level v3 with the arm as Box Edges. Ea uses the RAW line, because there is no Ea line yet.
- Acceptance only: R52_2706.

## 4. Results (owner pairs, human)

How to read them:

- Agreement: 1 when the frame with the higher reading is the frame the owner picked, 0 when it is not. Equal readings, a missing
  reading or a missing S count 0.5.
- CIs are burst bootstrap 95 %.
- Full tables, with coverage and per-bin rows for every arm, are in `report-2026-10-27.md`.

### 4.1 Box Edges alone

Paired differences (points). Arms:

- J: Canon JPEG;
- S: RAW Box;
- O: our shrunk luma on the JPEG's own per-window tone (oracle);
- O0: O without NR;
- E2 and S2: Box Shrink k 2.

| Contrast | < 1.70 (1285 / 189) | >= 1.70 (2150 / 94) | What it isolates |
|---|---|---|---|
| S - J | +0.8 [-1.1, +2.8] | +0.9 [-0.9, +2.7] | the whole switch |
| J - O | +0.7 [-1.1, +2.4] | -0.5 [-2.1, +1.2] | Canon NR, demosaic, sharpening, DCT (everything but tone) |
| O - S | -1.5 [-3.4, +0.3] | -0.5 [-2.3, +1.4] | the JPEG's own tone vs the Scoring Tone |
| Hc - S | -0.1 [-1.3, +1.2] | +0.0 [-0.8, +0.9] | the clip alone |
| E - S | -0.7 [-2.5, +0.9] | +1.0 [-0.3, +2.5] | JPEG-like curve on absolute exposure |
| Ea - S | -0.7 [-2.7, +1.2] | -1.6 [-3.3, +0.1] | the A candidate |
| Ea - J | **+0.1 [-2.1, +2.4]** (primary: PASS) | -0.7 [-2.5, +1.1] | |
| O0 - O | -0.3 | -5.5 (O0 - S -6.0 [-8.3, -3.7]) | our NR (k 1 vs none) |
| Ea2 - Ea | -0.6 | -6.7 (S2 - S -5.2 [-8.9, -1.6]) | stronger NR (k 2) |

Coverage (pairs with a reading on both frames):

| Noise | J | S | Ea | Ea2 / S2 | O0 / Ea0 |
|---|---|---|---|---|---|
| below 1.70 | 99 % | 99 % | 99 % | | |
| 3-6 | 70 % | 72 % | 71 % | | |
| >= 6 | 33 % | 29 % | 28 % | 79 / 76 % (agreement 39.6 / 43.8 %: more NR makes false edge tiles) | 3 % |

By noise bin (S - J, Ea - S):

| sn_ref | S - J | Ea - S |
|---|---|---|
| < 1.25 | -0.1 [-2.4, +2.0] | +0.6 [-1.4, +2.7] |
| 1.25-1.70 | +2.5 [-0.9, +5.9] | -3.2 [-6.9, +0.6] |
| 1.70-3 | -1.4 [-4.4, +1.6] | -0.8 [-3.1, +1.3] |
| 3-6 | +2.1 [-1.0, +4.8] | -1.2 [-3.4, +1.6] |
| >= 6 | +0.8 [-1.6, +3.7] | -2.9 [-8.2, +0.6] |

Below 1.70, by set (S - J):

| Set | Pairs / bursts | S - J |
|---|---|---|
| L | 975 / 147 | +0.8 [-1.3, +3.2] |
| C | 113 / 19 | +0.9 [-1.8, +3.5] |
| R | 136 / 8 | +3.7 [+0.0, +6.9] |
| V2 | 39 / 11 | -5.1 [-17.7, +5.6] |

### 4.2 The shown score S (level v3, the arm as Box Edges)

| Arm | < 1.70 vs runtime | >= 1.70 vs runtime (= S everywhere) | all |
|---|---|---|---|
| S everywhere (retire the switch) | +0.1 [-1.4, +1.7] | 0 | +0.0 [-0.5, +0.6] |
| J everywhere (JPEG line) | +1.0 [+0.1, +1.9] | -0.7 [-2.7, +1.3] | -0.1 [-1.3, +1.2] |
| Ea everywhere (RAW line) | +0.5 [-1.2, +2.4] | -1.3 [-2.7, -0.1] | -0.6 [-1.8, +0.5] |
| Ea everywhere (JPEG line) | -0.6 [-2.9, +1.6] | -2.3 [-4.6, -0.2] | -1.7 [-3.3, -0.0] |
| Hc everywhere | +0.6 [-1.1, +2.3] | -0.7 [-1.4, -0.1] (3-6: -1.6 [-2.9, -0.4]) | -0.2 [-1.0, +0.6] |
| Ea2 everywhere (k 2) | +1.2 [-0.5, +2.9] | -3.8 [-6.8, -1.0] | -1.9 [-4.0, -0.0] |

- Runtime agreement: 71.8 % below 1.70, 72.4 % at or above.
- "J everywhere" beating the runtime below 1.70 is the JPEG tone-range reject rule: 144 of 991 low-noise frames fall back to the RAW
  Box. The result is post hoc and has a CI near 0, so it is not actionable. Within-burst source mixing is rare (5 of 189 bursts).

### 4.3 Ground Truth Fusion Order Stability (H, C, P pairs; baseline = runtime at ff16856)

Top-5 here means both frames are in the top 5 of their burst by the baseline S (447 pairs). That is not the 258 of the old merged11z
definition in RULES.md.

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline (runtime, JPEG box < 1.70) | 1139.5/1478 (77.10%) | 0 (0.00%) | 331.0/447 (74.05%) | 0 (0.00%) |
| Retire the switch (RAW Box everywhere) | 1135.5/1478 (76.83%) | 11 (0.74%) (+3, -8) | 328.0/447 (73.38%) | 10 (2.24%) (+3, -7) |
| A: Ea below 1.70, RAW Box above | 1138.5/1478 (77.03%) | 12 (0.81%) (+6, -6) | 330.0/447 (73.83%) | 12 (2.68%) (+6, -6) |
| Ea everywhere (RAW line) | 1136.5/1478 (76.89%) | 52 (3.52%) (+24, -28) | 330.0/447 (73.83%) | 30 (6.71%) (+14, -16) |
| JPEG everywhere | 1124.0/1478 (76.05%) | 93 (6.29%) (+39, -54) | 327.5/447 (73.27%) | 23 (5.15%) (+10, -13) |
| Hc everywhere | 1134.5/1478 (76.76%) | 17 (1.15%) (+6, -11) | 330.0/447 (73.83%) | 11 (2.46%) (+5, -6) |
| Ea2 everywhere (k 2) | 1069.5/1478 (72.36%) | 127 (8.59%) (+28, -99) | 328.0/447 (73.38%) | 22 (4.92%) (+9, -13) |

- On H/C/P only the 125 C and P pairs below 1.70 can move under "retire" or "A". The large low-noise evidence is L and R
  (4.1, 4.2).

### 4.4 R52_2706 (acceptance only; owner: sharp; 6.5 stops under, JPEG tone range 5)

| Grey | Box Edges | S | Level |
|---|---|---|---|
| Runtime (JPEG rejected, so the RAW Box) | 0.241 | 100 | sharp |
| J | 0.031 | 25.5 | very soft |
| Ea (anchor lift 6.0) | 0.153 | 100 | sharp |
| Ea2 | 0.140 | 100 | sharp |
| S2 | 0.198 | 100 | sharp |
| Hc | 0.077 | 65 | likely |
| E | 0.055 | 65 | likely |
| O | 0.048 | 65 | likely |

- Ea and S pass.
- Hc, E and the JPEG-tone oracle fail: the absolute and capped tones leave the dark subject in the shadow end of the curve.
- The RAW Box's 0.24 is steep partly from its x70 gain clip, so it passes possibly for the wrong reason (5bu).

## 5. Why the old JPEG lead is gone (measured where stated, else inferred)

- Measured: removing the clip (Hc) does not change agreement (-0.1). Yet the Scoring Tone still clips 17 % of the low-noise boxes. The
  clip that cost 11.1 points on 11 fit-set bursts under merged14 (5aq) costs nothing on the two-pass Box Edges.
- Inferred:
  - The 240 px pass and the geometric mean make the q75 less sensitive to a clipped highlight region.
  - merged14 also read fa_p and es_n50 from the JPEG (its univariate gaps were +0.3 and +2.0) with J5 z-scores. Level v3 reads only
    Box Edges.
- Measured: the record already pointed this way. The pre-registered fresh low-ISO set had S = J (+0.4 [-4.1, +5.1], 5bc). The
  merged14 +2.3 had a CI touching 0, on 262 pairs that included fit scenes.

## 6. Cost (ms a frame, C++)

Measured numbers come from 5ci (single core, bif) and from today's microbenchmark.

- **The tone itself.**
  - Ea is one p99.9 and a 65536-entry LUT. A numpy LUT is 3.0 ms per 544 x 544 window, against 2.8 ms for the native `sharp_tone_m`;
    the LUT differs from the exact curve by at most 1 grey level.
  - In C++ it costs the same as the Scoring Tone it replaces: net 0 (inferred, about 1-3 ms either way).
  - A fused crxfast call (decode, shrink, luma, tone, no Python copies) saves 1-3 ms. That is a guess.
- **Retiring the switch: the route effect dominates.**
  - JPEG-route frames (48 % of six-shoot frames are below ISO 1600) skip the RAW Box today. Restoring it costs +35 ms a frame:
    RAW Box grey 13.6 plus RAW tile measure about 20 (STATUS).
  - If the JPEG box `sharp_measure` (19 ms, 5ci) runs only when a CR3 frame has no RAW reading (the J5 fallback), every other CR3
    frame saves 19 ms.
  - Folder mix: about +35 x 0.48 - 19 = **about -2 ms a frame**. If the JPEG measure stays for display, it is about +17 ms.
  - The JPEG region decode stays: the smear anisotropy `box_mb` and the Blur Meter read the JPEG crop (5ci).
- **What it forecloses.** 5ci measured the R/B planes left out entirely on the JPEG route at -105 ms (S identical, not shipped). The RAW
  Box luma needs R and B, and dropping them cost 19/281 level flips (5ci).
- **A as a separate render** (Ea below 1.70 only) costs the same as retiring the switch, plus the LUT, for no measured gain.

## 7. What is derived, measured, cited, guessed

- Measured (recomputed from the RAWs at ff16856): every pair number, coverage, the clip census, R52_2706, the tone timings.
- Derived and then checked numerically: the synthetic rise and level counts of the tones.
- Cited:
  - 5aq, 5ar, 5at, 5bc: the JPEG pipeline facts and the old gaps;
  - 5ci and STATUS: decode and measure ms;
  - 5bi: the Box Shrink filter.
- Guessed: the fused-call saving; the cause of the vanished clip effect (section 5).

Caveats:

- The L answers were read once before, for 5bc. Here they are read again for a different test, with no fit.
- L enriches J-vs-RAW discordant pairs. That inflates the size of the differences, not their sign.
- The S-level arms for C and H stacks are not held out: the Box Edges line was fitted on u_geo stacks. The Box Edges-alone table
  uses no fit.
- The bootstrap unit is the burst. C and H stacks cluster by scene, so their CIs are somewhat narrow.
- The eye-box, card, N and diagnostic level checks were NOT run for "retire the switch". Low-noise frames would read the RAW line
  instead of the JPEG line, so level shares can move.
- Kill criterion for the change: any eye/card/N/diag verdict worse than merged32 in `mh_truth.py gate`.

## 8. Recommendation and the one decision left

Recommendation: **retire the switch**. The RAW Box is the Own Render: full crxfast decode, Box Shrink k 1, MHC, Scoring Tone, at every
noise level.

Do not build:

- the Ea tone: no gain below 1.70, a loss above;
- a JPEG box above 1.70: a loss;
- stronger NR: a loss of 4-17 points at high noise.

Implementation notes for magpie:

- Stop reading `lib_*` for the score of a CR3 frame with a RAW reading.
- The route keeps the full decode.
- Compute the JPEG box measure only for J5 fallbacks.
- The level v3 Box Edges `split` offsets become unused for CR3. They should go, or stay for J5 only.
- Bump `MODEL_V` and `GATE_V`, then run `mh_truth.py gate` (pairs, eye, card, N, diag, shares) before merging.

**Owner decision:** retire the JPEG Box Switch (one RAW path at every noise level; the JPEG engine, the tone-range reject rule and two
fitted offsets go away; about -2 ms a frame). The cost is 4 pairs fewer on H/C/P and 10 top-5 flips there (+3 / -7). On all 1285
low-noise owner pairs it is neutral (+0.1 [-1.4, +1.7]). The alternative is to keep the switch as it is. Option A as a new render is
not recommended: it is no better than either.
