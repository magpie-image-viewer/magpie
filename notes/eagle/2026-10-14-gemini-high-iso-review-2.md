# Review: Gemini round-2 answers on high-ISO ranking (eagle, 2026-10-14)

Inputs:
- Brief: `notes/eagle/2026-10-14-gemini-high-iso-brief-2.md`.
- Answers: `notes/eagle/2026-10-14-gemini-high-iso-answers-2.md` (Gemini output, not the user; the user treats Gemini
  as a collaborator).
- Data package: `<workspace>/scratch/gemini-data/`.

Label sources used below:
- **human**: set P (the user's Pair Rating picks, as the fitted pair scale u).
- **physical (agent-made)**: the ladder stacks.

Check scripts (PROTOTYPE, `notes/eagle/proto/`):
- `2026-10-14-gemini2-region-tiles.py`: salient sub-crop and tile pooling on P.
- `2026-10-14-gemini2-tiles_ladder.py`: the same tile pooling on the ladders.
- `2026-10-14-gemini2-reg_d5.py`: registration on the static scene of D5.
- `2026-10-14-gemini2-crx_comb.py`: C-RAW step in the park shoots, per block.
- `2026-10-14-gemini2-scene_psd.py`: noise shape per scene and ISO.
- `2026-10-14-gemini2-kframe.py`: K-frame Fisher information.
- `2026-10-14-gemini2-sizing.py`: label sizing.

## 1. Bottom line

- Gemini used the data package this round. Its "Files used" list is credible: it lists D1-D7 and its numbers match
  them. It also read LibRaw `crx.cpp` and found the real per-block QP map. That was the most useful contribution.
- Five claims are wrong when checked:
  - The K-frame information loss.
  - The D3 "two steps per ISO".
  - The kernel's PSD check.
  - The Popowicz paper details.
  - The sizing formula.
- Two proposals were tested on human labels:
  - The salient sub-crop is killed by its own criterion.
  - Trimmed or median tile pooling gains at ISO >= 6400 on P (+0.034 / +0.048, CIs above 0) but loses on the static
    ladders. It is worth one confirmation spike, not adoption.
- New findings while resolving the contradictions:
  1. The 10 % noise-line shift follows the f-number. At f/2, a and b are 13 % higher than at f/4-f/11 on the same body
     and lens. Temperature, C-RAW, shutter mode and single power cycles are ruled out. Clock time is confounded (all
     f/2 frames come first). EFC adds a further +9-10 %.
  2. The C-RAW step depends on ISO and on local activity. Both happen inside one frame at ISO 12800.
  3. The Alias Map `a` at `field/libview.py:486` is a real bug. A second instance is at line 562.
  4. Raw-pixel NCC does fail at ISO >= 12800 on the static scene, but the runtime already matches on sigma-2 data.
     Near focus that works at 51200.

## 2. Verdicts per claim

### Executive summary and follow-ups
- E1 / P1 "Region choice is the main error; Green Detail on the user's crop reaches the human ceiling": WRONG as a
  mechanism, and the numbers are unsupported.
  - Measured: a salient 240 px sub-window, picked inside the registered 480 crop on the reference frame by maximum
    excess fine power, gives +0.000 [-0.040, +0.042] at ISO >= 6400 on P (15 bursts, 367 pairs), and +0.012
    [-0.019, +0.047] over all bands.
  - The pair crop's 0.822 is partly by construction: it is the crop the user judged, and it runs on another pair set
    (456 vs 367 pairs).
  - The "0.07 / 0.08 / 0.045" budget terms are not computed from anything.
- E2 / Q4.2 C-RAW step: NEW+USEFUL in part.
  - Correct: CRX has two quantiser modes in LibRaw `crx.cpp`.
    - Old header: a per-subband qParam that can update per line through `crxUpdateQparam`.
    - New header: a per-tile QP map on an 8-column x 2-row grid (`crxMakeQStep`). The step per coefficient is
      qStepBase + (q_step_tbl[qp] x qStepMult >> 3).
  - WRONG: "D3 shows 40 and 64 at 25600, 102 and 128 at 51200". Comb strength by period (fraction of coefficients on
    the lattice, |c| >= 3):
    - 6400: HL 25 (0.95), HH 50.
    - 12800: HL 40 (0.97), HH 80.
    - 25600: HL 64 (0.95) and 40 at 0.05; HH 128.
    - 51200: HL 102 (0.95) and 128 at 0.08; HH 204.
    - One step per band and ISO in the ladder zones. The values are q_step_tbl entries: 51>>1, 40, 64, 51<<1, so QP
      32 / 36 / 40 / 44, +4 per stop.
  - Measured on the park shoots, 2 frames per ISO, 2048 x 1536 plane-px windows, 64 x 64-coefficient blocks:
    - HL 20 (HH 40) at ISO 1600-5000; 25 (51) at 6400; about 28.5 (57) at 8000; 40 (80) at 12800.
    - At 12800 one frame mixes 25 and 40 by block activity: low-activity blocks 25:55 vs 40:5; high-activity blocks
      25:10 vs 40:36. Another frame is mostly 40, with 25 in a third of its flat blocks.
    - So the step rises with ISO above 5000 (floor QP 30 below) and is raised in textured blocks. Gemini's mechanism
      (texture raises QP) holds; its D3 evidence does not.
  - The old park1 record "HL 40 from ISO 2000" is wrong for 2000-5000: those frames read 20.
- E3 / Q4.1 the 51200 low-pass:
  - The onset is real and ISO-driven. Scene 2 (same scene, same lens and f/2) reads lag-1 0.000 / 0.003 / 0.027 and
    PSD ratio 0.98 / 0.955 / 0.82-0.83 at 12800 / 25600 / 51200, in both RAW and C-RAW.
  - The 3x3 kernel (c 0.0126, d 0.0056) reproduces lag-1 (0.0275) and the diagonal (0.0124). The claimed PSD
    match is WRONG: the kernel predicts a high/mid ratio of 0.866, observed 0.82-0.83.
  - A slow high-frequency roll-off with ISO also exists at 6400-25600 (0.98 to 0.955) with zero lag-1. So the filter
    has longer support or a second stage. "Identified" is too strong.
  - "A DIGIC pre-filter to stabilise column ADC readout" is unsourced speculation.
- E4 / P6 registration on D5:
  - Partly confirmed. Raw-pixel NCC (no low-pass, 160 px template, ±64 search) is within 2 plane px on only 0-12 % of
    frames at 12800-51200, mostly at the search edge.
  - With sigma 2: 83-92 % at 12800-25600 and 54-71 % at 51200 overall; near focus (|c| <= 25 px) 86-100 % at 51200.
    sigma 4 does not change this. Failures sit at |c| >= 45 px (median 82), where band powers do not need alignment.
  - "Mandatory sigma 2 pre-filter" is ALREADY KNOWN: the runtime matcher (`pairs.match_part`, `rgdlib.match_part`)
    already runs at sigma 2.0 with edge, NCC >= 0.5 and score >= 0.7 accept rules.
- Q4.1 PtP detection method (2D PSD/ACF on optical black): UNVERIFIED. The URL is the read-noise chart; no method
  page is cited.
- Q4.3 false-peak threshold, gamma >= 0.17 (texture / noise per plane px) for 1 % misses with a 180^2 template and
  ±64 search:
  - The derivation agrees with ours (d' ~ gamma^2 sqrt(M)).
  - It holds for spatially white texture. Natural texture is correlated, which lowers M_eff, and the sigma-2 low-pass
    raises gamma. So it bounds the raw matcher, not ours. ALREADY KNOWN in form; the constant is useful.
- Q4.4 K-frame Whittle bound, "Var(ΔD) x K/(K-1)": WRONG.
  - A shared unknown spectrum confounds only the common mode (all D_k moving together). The contrast D_k - D_l is
    orthogonal to it.
  - Numerically (Whittle Fisher matrix, 400 frequencies, f^-2 scene, SNR 0.3-3, K = 2 / 5 / 20): profiled /
    known variance of D_1 - D_2 = 1.000 (0.986 at K = 2, numerical).
  - Separately, the algebra drops a P_S factor in I_DP.
  - The real cost is the per-frame gain: with g_k unknown (g_1 fixed), Var(ΔD) x 1.36-1.37 at every K and SNR
    tested. A flat gain is partly collinear with the f^2 blur signature.
  - Normalising by the region mean (P / m^2, as Band Ladder does) removes most of it when the mean tracks the gain.
- Q4.5 cryo-EM:
  - "B-factors weight, not rank" is right.
  - Campbell et al. 2012 (Structure) on frame rejection: UNVERIFIED; plausible paper, the claim's detail is unchecked.
  - Gemini concedes the Band Shape kill.
- Q4.6 Popowicz et al. 2017: WRONG in detail. arXiv 1709.09458 is Adam Popowicz, Radlak, Bernacki and Orlov,
  "Review of image quality measures for solar imaging", Solar Physics 292 (2017), DOI 10.1007/s11207-017-1211-3.
  - 36 measures; Hinode SOT images; turbulence by the Random Wave Vectors method.
  - It recommends Helmli and Scherer's Mean, Median Filter Gradient Similarity and the DCT Energy Ratio.
  - The abstract reports no SNR sweep.
  - Gemini's first name, title, DOI, count of 34, SST data, "30 to 5 dB" and "top 3 includes Vollath F4" are
    fabricated.
- Q4.7 stratified design: correct, and it matches our round-1 correction. ALREADY KNOWN.
- Q4.8 provenance disclosure: accepted (it read KNOWLEDGE.md, libview.py, pairs.py and two notes in round 1).

### Open problems
- P2 "Fisher weight degenerates to the finest band near focus":
  - Contradicted by our data: on the ladders the finest octave alone is the worst near focus (0.752-0.766 vs 0.823
    equal sum).
  - The semi-synthetic benchmark (real defocused noise on sharp low-ISO crops, blurred on the green quincunx) is
    ALREADY proposed in our record (KNOWLEDGE 5q synthetic method). It is still the right tool.
- P5 "ES clock raises gain and noise": WRONG cause. All frames are electronic. The shift follows the f-number
  (section 3.2).
- P7 trimmed tile pooling: NEW in the registered, burst-relative form. Tested in section 3.1.
- P8 sizing "SE ~ 0.08 / sqrt(B)": WRONG. It misreads our 0.08 half-width at B = 40 as a coefficient. See 3.3.
- P9 Alias Map `a`: Gemini repeats the subband rule (sigma > 1.5 Q). With Q now known per ISO and activity it is
  plausible, but the actual defect is the bug in 3.4.
- Proposal 3, mandatory low-pass at ISO >= 25600: ALREADY SHIPPED (sigma 2 at every ISO).

## 3. Tests run

### 3.1 Tile pooling and salient sub-crop on set P (human)
- Data: registered 480 crops, 377 frames, 39 bursts, 1241 pairs with |du| > 0.28. The baseline reproduces the
  scoreboard exactly: full 0.803, ISO >= 6400 0.722 on 367 pairs. Per-frame gd_z differs from golden by up to 1.6 on
  a few frames (rgd1 numpy vs the current decode). The ranks agree.
- Kill criteria, stated before the run:
  - salient: kill if the >= 6400 difference < +0.03, or the all-band CI upper bound < 0.
  - trim: kill if the all-band difference < +0.01, or its CI lower bound < -0.01.
- Results, paired against full registered Green Detail, burst bootstrap:

| reading | all | < 1600 | 1600-5000 | >= 6400 |
|---|---|---|---|---|
| full (baseline) | 0.803 | 0.863 | 0.828 | 0.722 |
| salient sub-crop | +0.012 [-0.019, +0.047] | +0.009 | +0.020 | +0.000 [-0.040, +0.042] |
| trimmed tile mean | +0.011 [-0.017, +0.040] | +0.019 | -0.005 | +0.034 [+0.015, +0.059] |
| tile median | -0.001 [-0.040, +0.034] | -0.007 | -0.026 | +0.048 [+0.019, +0.081] |

  - salient: KILLED.
  - trim: killed by the pre-stated all-band rule (CI lower -0.017). Its >= 6400 gain is a post-hoc band finding, so
    it is a hypothesis.
- Ladders (physical labels), 12800+25600, fixed AF zone, 4 x 4 tiles, against the whole-zone Green Detail band:
  - tile median: under 6 px -0.05 to -0.16; all pairs -0.004 to -0.08.
  - trimmed mean: under 6 px -0.02 to -0.11; all pairs +0.008 to -0.04.
  - Gemini's own kill rule ("degrades on static stacks") fires.
- Reading: on static scenes equal-vote tiles lose the energy weighting (more noise). On real high-ISO bursts the
  robustness seems to pay (pose, occlusion, specular or background tiles). A hybrid keeps the energy-weighted sum and
  drops only outlier tiles (|r_kt - median_t| > k MAD). It is the candidate for a confirmation spike on independent
  human labels.

### 3.2 Noise-line shift between sessions: resolved (ladder cards, physical metadata)
- Median a and b by ISO, lens, f-number and shutter mode:
  - ISO 12800, 50 mm f/2 electronic: a 35.3, b 8857.
  - f/4: 32.8 / 7820. f/5.6: 32.5 / 7812.
  - 70-200 + 2x, f/5.6 / f/11: 31.2 / 7867, 31.1 / 7912.
  - f/2 EFC: 36.9 / 9663.
  - Same pattern at 6400 and 25600 (25600 f/2 68.3 / 34579 vs f/4 63.1 / 30951).
- Ruled out:
  - Temperature: 42-56 C in both groups.
  - C-RAW: scene 2 C-RAW vs RAW within 2 %.
  - A single power cycle: the camera was powered on 3 times in the f/2 group and 4 times in the slower group. Each
    group is internally stable to about 1 %.
- Not separable: every f/2 frame comes before 23:49, every slower frame after, and the 50 mm lens appears in both.
- Cause (inference): an aperture-dependent raw gain at f/2 (about +13 % in a, the DN per electron), the known
  wide-aperture compensation of microlens vignetting. b rises about as much as a, not as a^2.
- Test that settles it: one session, alternate f/2 and f/4 with the cap on and on a flat field, at ISO 12800.
- ISO 800 differs: f/2 EFC b 69 vs electronic 107.
- EFC adds +9-10 % in b over electronic at the same f/2.
- Consequence: the Frame Noise folder pool (step 2) keys on model, ISO, shutter mode and bit depth, not on f-number.
  In a folder with mixed apertures (f/2 and f/4 or slower) the pooled a is off by up to 13 %. Our model says a 1 %
  noise error costs 0.02-0.06 of fine-band pair accuracy. Per-frame a (step 1) is unaffected.

### 3.3 Label sizing (set P, human)
Disagreement rate q of two readings and the burst-bootstrap SE of their paired pacc difference (39 bursts, 31-34
pairs per burst):

| pair of readings | q | difference | SE | half-width at B = 10 / 20 / 35 / 60 |
|---|---|---|---|---|
| merged11 + RGD vs merged11 | 0.043 | +0.018 | 0.0068 | 0.026 / 0.019 / 0.014 / 0.011 |
| gd_z vs merged11 | 0.194 | +0.025 | 0.0176 | 0.068 / 0.048 / 0.036 / 0.028 |
| gd_z vs merged11 + RGD | 0.149 | +0.006 | 0.0154 | 0.060 / 0.042 / 0.032 / 0.024 |

- Rule of thumb: SE ≈ 0.24 sqrt(q / B) at about 32 pairs per burst. Independent pairs would give 0.177 sqrt(q / B),
  so the design effect is about 1.8.
- Bursts needed for a 95 % half-width h: B ≈ (1.96 x 0.24)^2 q / h^2 = 0.22 q / h^2.
  - h = 0.03: B ≈ 246 q (37 bursts at q 0.15; 10 at q 0.04).
  - h = 0.02: 553 q (83 bursts at q 0.15).
- Rating only disagreement pairs needs about q times fewer pairs for the same SE of the difference. Keep a random
  stratum for absolute pacc.

### 3.4 Alias Map `a`: a real bug
- `field/libview.py:486` passes `rd['est']['a']` to `aliasmap.tiles`. That is the frame's own Frame Noise slope from
  `rawgate._noise_read`, used whether or not it passed `framenoise.own_ok`.
- The chain-resolved slope exists: `rawgate.noise_of(row)` returns `raw_a_used` and `raw_step`, else the own slope
  only if `own_ok`.
- The same pattern is at `field/libview.py:562`: `detect_edge_mask(..., est['a'], ...)` for the RAW edge mask layer.
- Evidence: KNOWLEDGE 5p, an ISO 640 frame. Own a 0.608 (rel. se 0.46, rejected by `own_ok`) drew 71 % of tiles and
  95 % of an out-of-focus bench. With the folder pool 1.48: 18 % / 12 %. With the flat-tile truth 1.70: 14 % / 0 %.
- Fix (for sparrow, not done here): take `a, step = rawgate.noise_of(r_row)` and skip the layer when `a` is NaN. Apply
  the same at line 562. Display only, no version bump.

### 3.5 Registration on D5 (physical, static scene)
Numbers in section 2, E4. Conclusion: the shipped sigma-2 matcher is adequate near focus at 51200 on this scene.
Raw-pixel matching is not usable at ISO >= 12800. No spike.

### 3.6 K-frame Fisher information
Numbers in section 2, Q4.4. A shared unknown spectrum costs nothing for pairwise blur contrasts. An unknown per-frame
gain costs about 27 % of the information (Var x 1.37). Use the region mean to remove the gain.

## 4. What changes in our plan

1. Fix the Alias Map `a` (two lines, display only).
2. Frame Noise pool key: add an f-number bucket (f/2.8 and wider vs slower), or pool per burst. This needs a short
   check on a mixed-aperture folder first.
3. Sizing for the 690 new frames: about 35-40 bursts for a +0.03 effect between readings that disagree on 15 % of
   pairs; 10 bursts suffice for close variants (q 0.04). Use a random stratum plus a disagreement stratum, with
   inclusion probabilities logged.
4. One sparrow spike: "Robust tile pooling of Registered Green Detail at high ISO" (outline in section 5). Adopt only
   on held-out human labels.
5. Record: the C-RAW step table (ISO and activity), the 51200 onset, and the aperture gain (KNOWLEDGE 5w).

## 5. Sparrow spike outline (justified, small)

- Question: does outlier-robust pooling of per-tile burst-relative Green Detail beat whole-crop Registered Green
  Detail at ISO >= 6400 without losing on static stacks?
- Variants on the registered 480 crop with 4 x 4 tiles:
  - (a) tile median;
  - (b) 25 % trimmed mean;
  - (c) energy-weighted sum after dropping tiles with |r_kt - median_t r_kt| > 3 MAD (hybrid);
  - (d) full (baseline).
- Data:
  - P (human, the in-sample discovery set: report it, do not decide on it).
  - hiiso (human, 6 stacks, 110 pairs).
  - The 690 new frames once rated (human; the decision set).
  - Ladders (physical): the no-loss check.
- Metric: paired pacc vs (d), burst bootstrap, ISO bands < 1600 / 1600-5000 / >= 6400.
- Kill criterion:
  - On the decision set at ISO >= 6400, the best variant's CI lower bound <= 0.
  - Or on the ladders under 6 px, a loss below -0.03 with CI upper bound < 0.
  - Pre-register (c) as the primary variant.
- Cost: under 1 h on P and the ladders with the prototype `notes/eagle/proto/2026-10-14-gemini2-region-tiles.py`.
  The decision run waits for labels.

## 6. Round 3

Worthwhile, narrower: `notes/eagle/2026-10-14-gemini-high-iso-brief-3.md`.
