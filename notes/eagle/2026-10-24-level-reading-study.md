# Which reading can carry the absolute level? (RAW Edge Width and the one-shot S)

eagle, 2026-10-24. Follows `notes/eagle/2026-10-24-gemini-math-review.md` (F1, section 5) and sparrow's merged25 patch (branch
`sparrow-merged25`, 01c513e, not merged).

Label sources:
- u_geo (stack geometry fitted to the owner's picks and anchors): **human-derived**.
- N grades: **human**.
- Owner diag verdicts (`testsets/diag-2026-10/CASES.txt`): **human**. They are used as checks only, never as fit targets.
- Scene grouping of the stacks: **agent** (inferred).
- No agent labels are used.

Scripts are in `magpie-data/eagle-level-study/`, run by path. Every reading was recomputed from the RAWs at 01c513e, through
sparrow's read-only worktree.

## 1. Answer

1. **Yes, RAW Edge Width is the weak link of merged25, and a refit of the edge-sigma S path cannot fix it.** The reading barely
   moves with blur and its in-focus value depends on the scene:
   - ew_s grows only 0.23 log2 per octave of blur over the whole range, and 0.63 near focus.
   - In-focus frames (D < 2 px) read a median ew_s of 1.35 px, with q10 to q90 of 0.40 to 2.02 px.
   - The in-focus floor varies by 0.80 log2 across stacks. That is 1.3 octaves of blur, after the noise term.
   - So `4 s` puts the median in-focus frame at 5.4 px, which is very soft. A fitted map from s to D has slope 1/0.23. It
     multiplies that scatter by about 4: held-out residual sd 1.8 to 3.8 octaves.
   - In a joint model ew_s and x_E add nothing: hard AUC 0.831 without them, 0.829 with them.
   - ew_s keeps its use as an in-stack order reading: median within-stack Spearman +0.89.
2. **No single reading carries the absolute level alone.** On the hard split (in focus, D < 2 px, against D 3-8 px), across
   stacks, the best single readings reach an AUC of only 0.80 to 0.87. The in-focus floor of every reading varies across stacks
   by 0.6 to 1.4 octaves of blur.
   - These floor offsets are **shared** between readings (rank correlation 0.4 to 0.97). So their cause is the content (or the
     u_geo floor), not reading noise, and combining readings does not cancel it.
   - About **0.75 octave per frame** is the level error a one-shot model has on this data.
3. **Recommendation: a new joint one-shot model (review section 5), not a refit of the S path.**
   - One u per frame is fitted from the frame's own readings, jointly on the owner's pair picks (order) and on u_geo (level).
   - The same u gives the rank and S.
   - A held-out pilot fitted on u_geo alone already gives the level shares in the table below, against merged24 (too lenient)
     and merged25 (too strict at focus).

   | Model | D < 2 px: sharp / at least likely | D 3-6 px: sharp / at least likely | D > 6 px: sharp / at least likely |
   |---|---|---|---|
   | Pilot | 41 % / 75 % | 7 % / 30 % | 1 % / 4 % |
   | merged24 | 81 % / 96 % | 43 % / 74 % | 20 % / 39 % |
   | merged25 | 26 % / 37 % | 12 % / 24 % | 5 % / 10 % |

   The order side (pair rows) is what the spike must add (section 6).

## 2. Data and protocol

- **Stacks.** 59 H + C stacks (21 H, ISO 6400-51200; 38 C, ISO 100-25600), 823 frames, all on the Pair Rating crop: the
  reference crop moved by the frame's registration shift, as `pairscore.score_burst`. 0 frames missing, 0 errors.
  - 40 stacks have an in-focus frame (D < 2 px, 73 frames); 690 frames have D > 3 px.
  - Every stack is at f/5.6 (airy 1.22 px on every frame), so the aperture term cannot be tested on these data.
- **N.** 134 of the 200 N frames resolve locally (96 sharp, 34 slight, 4 soft), read on the camera AF box (all 134 have a single
  box).
- **Readings recomputed** per frame (`collect.py`):
  - the merged inputs exactly as `score_burst` builds them: fa_p, fa_tile75, sn_ref, es_n50, x_E, tdf, tdm, box_src, airy;
  - raw_ew_s / se / state, fa_tiles, raw_cut;
  - `u_sb1`, the stage-B u_hat of the frame alone (C = 0, its own z): merged25's one-frame fallback;
  - `u_glue`, stage B plus the stage-A sum over the frame's own terms, not burst-centred;
  - `u_burst`, the shipped in-stack u_hat (burst-relative, for reference only);
  - merged25 S, alone and in its stack.
- **Reproduction.** merged25 in-stack levels by u_geo band reproduce sparrow's numbers exactly: D 1.4-2 px gives 19/8/23/23
  (n 73), D > 6 px gives 28/29/83/451.
- **Statistics** (`analyze.py`, `floor.py`, `floorcorr.py`):
  - Spearman pooled and within each stack.
  - Concordance on within-stack pairs with |du_geo| >= 0.5.
  - The in-focus floor: per stack, the median reading over its D < 2 px frames. Its spread across stacks is reported raw, by
    ISO band, and after a regression on log2 sn_ref (the noise term a model is allowed to use).
  - The floor spread in octaves of blur: the residual sd divided by the within-stack slope near focus (D 1-12 px, stack fixed
    effects).
  - AUC of D < 2 against D > 3 (easy) and against D 3-8 px (hard, cross-stack pairs only), stack bootstrap with 300 draws.
  - N AUC of sharp against the rest, burst bootstrap with 1000 draws.

## 3. Table per reading

Every reading is signed so that larger means blurrier (a `-` suffix means the reading was negated). Floors are in the reading's
own units: log2 for ew_s, x_E and cut; log10 for tdf and tdm.

| Reading | n | rho pooled | rho within stack: median, stacks >= 0.8 | concordance on pairs with abs(du) >= 0.5 | in-focus floor sd across stacks, raw | floor by ISO band, < 1600 / 1600-5000 / >= 6400 | floor vs log2 sn_ref, rho | floor sd after noise, in blur octaves | AUC D<2 vs D>3 [stack CI] | hard AUC D<2 vs D 3-8, cross-stack [CI] | N AUC sharp vs rest [burst CI] |
|---|---|---|---|---|---|---|---|---|---|---|---|
| log2 ew_s (edge / texture) | 740 | +0.39 | +0.89, 32/53 | 0.642 | 0.80 | +0.26 / +0.30 / +0.57 | +0.17 | **1.28** | 0.861 [0.808, 0.907] | 0.815 [0.734, 0.888] | 0.725 [0.610, 0.854] |
| x_E- (shrunk ew_s) | 740 | +0.22 | +0.89, 30/53 | 0.489 | 0.77 | +0.27 / +0.30 / +0.57 | +0.17 | 1.36 | 0.840 [0.771, 0.900] | 0.811 [0.707, 0.890] | 0.723 [0.608, 0.842] |
| log2 raw_cut- | 823 | **+0.79** | +0.91, 48/56 | 0.954 | 0.51 | +2.00 / +2.04 / +2.62 | +0.58 | 0.92 | **0.931** [0.896, 0.965] | 0.803 [0.744, 0.869] | 0.742 [0.664, 0.817] |
| fa_p- | 742 | +0.41 | +0.88, 36/59 | 0.701 | 0.30 | -0.69 / -0.58 / -0.17 | +0.64 | 1.10 | 0.862 [0.807, 0.926] | 0.817 [0.741, 0.890] | 0.739 [0.668, 0.824] |
| fa_tile75- | 327 | +0.56 | +0.90, 32/42 | 0.862 | 0.054 | -0.34 / -0.26 / -0.32 | +0.37 | 0.64 | 0.890 [0.823, 0.935] | **0.866** [0.803, 0.921] | 0.735 [0.630, 0.862] |
| tdf- | 823 | +0.75 | +0.87, 37/59 | 0.842 | 1.15 | -3.51 / -2.64 / -1.47 | +0.68 | 1.36 | 0.922 [0.884, 0.956] | 0.785 [0.732, 0.851] | 0.728 [0.608, 0.845] |
| tdm- | 823 | +0.79 | +0.90, 48/59 | 0.959 | 1.01 | -4.70 / -3.81 / -2.66 | **+0.79** | 1.34 | 0.906 [0.869, 0.941] | 0.734 [0.694, 0.785] | 0.646 [0.529, 0.759] |
| es_n50- | 788 | -0.09 | +0.77, 29/59 | 0.373 | 0.047 | -0.27 / -0.20 / -0.27 | +0.13 | 1.20 | 0.646 [0.523, 0.784] | 0.753 [0.648, 0.877] | 0.688 [0.516, 0.904] |
| u_sb1 (stage B alone) | 823 | +0.31 | +0.90, 38/59 | 0.467 | 0.71 | +0.84 / +1.02 / +1.75 | +0.42 | 0.96 | 0.896 [0.809, 0.958] | **0.863** [0.785, 0.928] | 0.791 [0.657, 0.898] |
| u_glue (own stage A + B) | 823 | +0.74 | +0.90, 46/59 | 0.907 | 2.77 | -6.87 / -4.03 / -1.73 | +0.72 | 0.87 | **0.944** [0.917, 0.973] | 0.849 [0.792, 0.906] | **0.799** [0.674, 0.887] |
| u_burst (shipped, burst-relative) | 823 | +0.59 | +0.91, **56/59** | **0.957** | 0.79 | +0.48 / +0.79 / +0.43 | +0.15 | 0.50 | 0.903 [0.875, 0.932] | 0.765 [0.677, 0.846] | n/a |
| merged25 S- alone | 823 | -0.10 | +0.83, 33/59 | 0.330 | 26.6 S | -42.5 / -31.6 / -30.1 | +0.16 | 2.26 | 0.686 [0.591, 0.773] | 0.738 [0.641, 0.821] | 0.677 [0.557, 0.802] |
| merged25 S- in stack | 823 | +0.34 | +0.89, 39/59 | 0.725 | 29.8 S | | +0.07 | | 0.807 [0.745, 0.859] | | |
| sn_ref (control) | 823 | +0.39 | -0.29, 1/59 | 0.416 | | | | | 0.793 [0.702, 0.870] | | 0.542 |

Notes on the table:
- **Easy AUC is mostly the noise confound.** sn_ref alone gives an easy AUC of 0.79: in-focus frames sit mostly in low-ISO C
  stacks (18 of the 40 in-focus stacks are below ISO 1600). The hard AUC and the floor spread after the noise term are the
  numbers that matter for the level.
- **Within-stack, the relative readings are excellent** (hard AUC inside a stack, D < 2 against D 3-8 px):

  | Reading | Hard AUC inside a stack |
  |---|---|
  | fa_tile75 | 0.978 |
  | u_burst | 0.971 |
  | tdm | 0.966 |
  | u_glue | 0.961 |
  | tdf | 0.957 |
  | cut | 0.918 |
  | ew_s | 0.784 |

  The level fails across stacks, not inside them.
- **The floor offsets are shared** (`floorcorr.py`, 32 stacks, rank correlations of the per-stack floor residuals):

  | Reading pair | rho |
  |---|---|
  | tdf and tdm | 0.97 |
  | ew_s and tdf | 0.78 |
  | ew_s and u_sb1 | 0.79 |
  | cut and u_sb1 | 0.72 |
  | fa_tile75 and es_n50 | 0.85 |

  Against the stack's fitted floor F they are near 0 (-0.07 to +0.15; F spans only 0.66-1.0 px). A common per-stack cause
  moves every reading the same way. Most likely it is the content: an in-focus scene with little fine structure reads like a
  slightly defocused detailed one. An error in the u_geo px scale of a stack is also possible. These data cannot separate the
  two.
- **The record agrees.** 5ap killed raw_cut as u_abs near focus: residual sd near focus about sd(u), with good relative use.
  Here it has the best pooled rho (+0.79) and easy AUC (0.93), but on the hard split it scores only 0.80. My review (section 5)
  called raw_cut "the best single-frame absolute reading on record". That is true only for the easy split. Corrected in the KB.
- **RAW Edge Width is not monotone far from focus.** Its concordance is 0.64, and 18 of 411 frames at D > 12 px sit on the
  estimator's table floor of 0.40 px. Merged25 calls those frames sharp (4 s = 1.6 px). On N, 24 of 96 human-sharp frames sit on
  the same floor. **The floor value is no proof of sharpness.**

## 4. ew_s as a level

| u_geo band | n | ew_s median (q10, q90), px | 4 s median, px |
|---|---|---|---|
| D 1.4-2 | 65 | 1.35 (0.40, 2.02) | 5.4 |
| D 2-3 | 52 | 1.54 (0.98, 2.44) | 6.2 |
| D 3-6 | 87 | 1.99 (1.10, 3.71) | 8.0 |
| D 6-12 | 125 | 2.34 (1.50, 3.87) | 9.4 |
| D > 12 | 411 | 3.01 (1.24, 6.84) | 12.0 |

- Fit: log2 ew_s = 0.41 + 0.23 u_geo (n 740, 58 stacks). A uniform disc predicts log2 s = u - 2 plus a floor.
- Quadrature fit s^2 = s0^2 + (D/k)^2: s0 2.2 px, and k runs to its 30 bound, against 4 for a disc; rms 0.98 log2. The reading
  saturates: it reads the narrowest structure that is left (other depths in the crop, the content's own edge width), and its
  window limits how wide an edge it can measure.
- Held-out inverse (stack LOSO, D from s):

  | u_geo band | Median residual, log2 | Residual sd, log2 | sd of u_geo in the band |
  |---|---|---|---|
  | Near focus (D < 3 px) | -2.6 | 1.8 | 0.29 |
  | D 3-6 px | -3.5 | 3.7 | 0.26 |
  | D > 6 px | +1.3 | 3.8 | 0.93 |

- N human-sharp frames with an edge reading (96): ew_s median 1.08 px (q10 0.40, q90 1.39), so 4 s is 4.3 px. That is soft
  against a 1.5 px limit, except for the frames pinned at 0.40.
- **Verdict: ew_s cannot be a level, neither through 4 s nor through any monotone map.** It stays usable as an in-stack order
  reading near focus. It is a weak input to a joint model, with weight about 0 in the pilot.

## 5. Plain answer to the owner's question

**"Can we fix that with a refit, or do we need to get away from that logic?"** Get away from it. merged25 builds the score from
one reading, RAW Edge Width, and that reading cannot tell how blurred a frame is:
- an in-focus face and a 6 px defocused branch can show the same edge width;
- the same in-focus sharpness reads 0.4 px on one scene and 2 px on another.

No refit of that one reading can fix this. merged24 was too lenient for the same reason (a 4x scale error on top). merged25 fixed
the scale and is now too strict, and still noisy.

**"Is Raw Edge Width the weak link?"** Yes, for the level. It is still a fair in-burst order signal near focus, but in a joint
model it adds nothing to the level.

**What to do instead.** Build one model that reads every single-frame measurement together and is fitted on both kinds of the
owner's answers: which frame of a pair is sharper (order) and how blurred the stack frames are (level). The same number gives the
rank and the score. A first held-out try on the stacks alone already sits between the two failures (shares in the table of
section 1).

**What "just right" can mean.** Even a good one-shot model misreads some frames by about one level: two scenes in perfect focus
do not look equally detailed. So "just right" is a set of share targets on the owner's data, not a promise for every frame. The
owner sets the targets once. They are never tuned to the debug frames.

### Testable acceptance criteria (proposal; the owner fixes the numbers before the run)

All criteria are measured held out by scene, recomputed from the RAWs at the commit under test.

1. **Level on the stacks** (u_geo human-derived; the owner's sharp line D < 3 px is `P_PX`):
   - D < 3 px: at least 50 % sharp and at least 80 % sharp or likely.
   - D 3-6 px: at most 25 % sharp.
   - D > 6 px: at most 10 % sharp or likely.
   - D > 12 px: at least 80 % very soft.
   - Reported per ISO band and per set.
2. **N** (human): sharp-vs-rest AUC at least 0.74, burst CI reported. At most 3 % of human-sharp frames at very soft (merged14
   had 11 of 129).
3. **Pairs** (human): agreement per set (H, C, P, R) and ISO band (< 1600, 1600-5000, >= 6400), paired against merged24 on the
   same pairs, scene bootstrap. Kill: any cell with a paired CI entirely below 0. Report the rules' order-stability table (all
   pairs and top 5) computed fresh, not from a frozen file.
4. **Owner diag frames** (human, 44 frames): shares and a per-frame list, reported as a check. An owner-sharp frame at very
   soft is investigated, never fixed by a constant.
5. **One-shot** (code test): every frame's u and S are identical when scored alone and in its burst (difference 0).
6. **Physics, not credits:**
   - no ew_se term, no Wiener k, no fixed bonus;
   - the limit is log2 hypot(F, airy) + BETA Ln, with F the stack floor (D_PIX 0.9) and BETA 0.12 as fitted elsewhere, not
     retuned to the shares;
   - noise enters u only through fitted Ln interactions;
   - every comparison is in log2 equal-disc diameter, sensor px (no Gaussian sigma against a disc).
7. **Not testable here**, stated as derived: the aperture dependence, since every stack is at f/5.6. The card sweeps at f/16
   (agent-derived u, KB 5an) are the first check.

## 6. Spike design (one bounded sparrow job)

**Name:** Joint Level *(proposed)*. A one-shot u fitted on pairs and stacks together.

**Step 0, sample first (stop and report before the full run):**
1. Extend `analysis-scripts/pairval/validate.py` with an option, not a new harness. It stores, per crop frame, raw_cut, raw_ew_s,
   raw_ew_se, raw_ew_state and fa_tiles from the `ro` dict of `track.measure` (the same keys as `eagle-level-study/collect.py`).
2. Run it on 3 H stacks, 3 C stacks and 2 P bursts.
3. Check:
   - the values equal `collect.py` on the same frames (difference 0);
   - the 59 u_geo stack keys all resolve;
   - the number of frames per set.

**Inputs (frame only, no burst term):**
- log2 raw_cut, fa_p, fa_tile75 with a missing flag, tdf, tdm, les = ln es_n50, Ln;
- the interactions Ln x cut, Ln x fa_p, Ln x tdf, Ln x tdm;
- a second arm adds log2 ew_s and x_E (expected: no gain);
- no Green Detail, Burst Octaves, registration or burst median.

**Model:** u = b0 + b . z(own readings), on standardised features (ridge). Then:
- rank by u;
- p_blur3 = sigma(K (log2 3 - u)) with K = 2.52;
- S = 100 x 2^-max(0, u - u_lim), with u_lim = log2 hypot(0.9, airy) + 0.12 Ln;
- bands 74 / 45 / 28 unchanged;
- caps unchanged: no edge reading, SN_MAX, motion (likely).

**Fit rows:**
1. **Pair rows** (human):
   - the decided picks of H, C, P and R (scoped roots), not focusdb verdict expansions;
   - loss -log sigma(K (u_loser - u_winner)), with ties left out;
   - weight 1/sqrt(pairs per burst).
2. **Absolute rows** (human-derived):
   - the u_geo frames of the 59 stacks;
   - loss (u - min(u_geo, 4))^2 / 0.75^2;
   - weight 1/n frames per stack.
3. Mixing weight gamma between the two parts, from {0.3, 1, 3}, chosen by inner LOSO on the training scenes only.

**Held out:**
- leave one scene out; scenes from `validate.assign_scenes` (capture-time chain);
- the stack scenes as in `pilot.py` (H 6 by crop, C 12 by file-number chain), so both rows of a scene leave together;
- R and P bursts by their own scenes;
- 95 % CI by scene bootstrap, with row counts.

**Report:** the criteria of section 5, one table each, with arms merged24, merged25, Joint Level and Joint Level + ew_s.
- The strictness curve (shares at limit shifts of -0.5 to +0.75 octave) is reported as information for the owner. The limit is
  **not** moved to meet the shares.

**Kill rules (any one stops the spike for the owner):**
- **K1.** Any set x ISO band with a paired pair-agreement CI entirely below 0 against merged24 (order).
- **K2.** N AUC below 0.74.
- **K3.** Held-out D > 6 px frames at sharp or likely above 10 %, or D < 3 px frames at sharp or likely below 70 %.
- **K4.** More than 3 % of human-sharp N frames at very soft.
- **K5.** The one-shot test fails on any frame.
- **K6.** More than 5 % of the top-5 pairs flipped against merged24 with a net loss.

**Pilot evidence for the level side** (`pilot.py`; stacks only, no pair rows, ridge lambda 3, LOSO over 18 inferred scenes):
- floor residual median +0.30, sd across stacks 0.77;
- hard cross-stack AUC 0.829;
- within-stack rho median +0.90 (45 of 59 stacks at or above 0.8, against 56 of 59 for the shipped u_burst; pair rows must win
  that back);
- levels by u_geo band:

  | u_geo band | sharp / likely / soft / very soft |
  |---|---|
  | D < 2 | 30/25/9/9 |
  | D 2-3 | 12/23/15/10 |
  | D 3-6 | 7/23/34/35 |
  | D > 6 | 4/21/44/522 |

- Lambda 0.3 to 10 gives the same picture.
- Dropping readings changes the hard AUC by little: cut -0.010, les -0.011, fa_tile75 -0.004, ew_s + x_E +0.002.
- Strictness curve (`sweep.py`; limit shift: percent sharp / sharp-or-likely):

  | Limit shift | D < 2 | D 2-3 | D 3-6 | D > 6 |
  |---|---|---|---|---|
  | 0 | 41/75 | 20/58 | 7/30 | 1/4 |
  | +0.25 | 55/84 | 28/75 | 16/43 | 1/7 |
  | +0.5 | 67/86 | 43/82 | 21/51 | 3/10 |

  The pilot fails the proposed D < 3 px criterion at shift 0. It weights all 823 frames, and 591 of them are past 6 px. The spike
  should report whether pair rows and a near-focus Huber loss help before anyone moves the limit.

**Separate runtime bug (not part of the spike):** `pairscore.score_burst` does not pass ew_s, ew_state, fa_tiles or raw_cut, so
Pair Rating scores another model than the viewer. Fix it with the Joint Level change, or earlier.

## 7. What is checked, derived, guessed

- **Checked numerically:**
  - every number in sections 1-4 and 6, from the recomputed readings;
  - merged25 shares reproduce sparrow's;
  - merged24's rule re-applied to the same readings (`m24.py`): D < 2: 59/11/3/0; D 2-3: 37/17/5/1; D 3-6: 43/30/17/9;
    D > 6: 116/113/93/269.
- **Derived:**
  - that a disc of D predicts log2 s = u - 2 (review, checked there);
  - that shared floor residuals cannot be averaged away by combining readings.
- **Inferred (agent):**
  - the scene grouping;
  - the cause of the shared floor (content against the u_geo scale; not separated);
  - that the ew_s saturation comes from residual structure and the window limit.
- **Not tested:**
  - the aperture term (all f/5.6);
  - the 66 N frames that are not local;
  - ISO >= 6400 in-focus floors rest on 12 stacks.
