# Decision confidence vs noise for the Fusion Score (eagle, 2026-10-25)

Design note for magpie. No runtime change. Labels: the owner's pair picks H, C, P (**human**, 1478 decided pairs, 24 inferred
scenes); the owner's repeat answers (**human**); the 2026-10-25 card stacks with the Burst Octaves peak as reference
(**owner-endorsed reference, not per-frame ratings**); scenes inferred from capture time (`validate.assign_scenes`, agent
inference). Scripts and outputs: `<magpie-data>/eagle-noise-confidence/` (a_pairs .. m_ci). Prototypes:
`notes/eagle/proto/2026-10-25-nc-quadrant-spread.py`, `notes/eagle/proto/2026-10-25-nc-level-evidence.py`.

## 1. Answer

1. **The in-burst order is not "uncalibrated" at high noise; the shown score S is.** At equal model gap, the owner agrees with
   the rank logit (own Stage-A order) equally at every noise level: logistic noise interaction +0.02 per Ln [-0.46, +0.34]
   (scene bootstrap, 1478 pairs). The S ranking loses its slope with noise: -1.06 per Ln [-1.88, -0.57]; S agreement 92.9 % below
   ISO 1600, 65.6-65.9 % at 12800-25600 and **48.7 % [38.6, 58.8] at ISO 51200** (merged27, 195 pairs). The card ISO ladder agrees:
   sharp vs soft AUC of S 0.90-0.98 up to ISO 25600, **0.47 at 51200**, while the frame's own Stage-A sum keeps 0.92.
2. **The cause is a path, not a variance.** S agreement by path pair is 71-97 % when both frames have an edge reading at every
   noise level; when both are on the fallback (own u_hat) at ISO >= 6400 it is 29 % (merged27, 372 pairs: inverted by the
   ungated x_E pin) and 45 % (merged28, 614 pairs). Noise moves frames onto the fallback (edge path 79 % / 55 % / 18 % of pair
   frames for Ln < 1 / 1..2.09 / above the clip). At Ln above the stage-B clip (sn_ref > 8.94) a fallback frame with no
   verified reading of its own gets S = the noise prior b0 + b_Ln Ln (about 20-28, very soft): **a direct noise penalty**, which the
   standing rule "noise limit only" forbids.
3. **Measurement noise itself is small.** The frame's own quadrant spread of the pair gap is 0.08-0.22 octave at every ISO; it
   marks the S coin flips correctly (pairs inside 1.645 sigma agree 50.4 % at ISO >= 6400) but it does not explain the remaining
   disagreement (outside the band only 72.9 % at ISO >= 6400, where Phi(t) predicts > 95 %).
4. **The owner is not a coin flip on these frames.** Re-asked decided pairs: H (ISO >= 6400) 42 same / 1 flipped / 6 cannot-tell
   of 49; C 12 / 0 / 5; V2 designed repeats 7 / 2 / 6. His own cannot-tell answer is the "about the same" mechanism.
5. **Recommendation** (section 4): (a) a per-frame **Level Evidence** state measured by the frame itself (measured / blur-evidenced /
   noise-limited); a noise-limited frame shows no level and no S number (it is ranked, never penalised); (b) per frame a level
   range from sigma_u; (c) for side-by-side S comparisons an "about the same" band from the pair's own quadrant spread,
   |dS_oct| < 1.645 sigma_d; (d) the burst order stays the rank (own Stage-A order), with no noise band, since its accuracy does
   not fall with noise. All constants are from the frame, the shipped model (s_B) or a stated false-call rate; the pair data only
   check them.
6. The six top-5 flips: **5 of 6 fall inside every band** (S gaps 0-0.33 octave at ISO 25600-51200, 4 of 5 involve a
   prior-only frame). The sixth (P, ISO 1000, R52_0818 v R52_0827) is outside every band: a merged28 defect, not noise (section 6).

## 2. Problem

Quantity: the probability that the model's order of two frames (or a frame's level) agrees with the owner, as a function of
what the frame can measure about itself. Observation model: S = 100 2^-max(0, e), e = u_abs - u_lim; u_abs from one of two paths
(field/merged.py burst_explain): edge path u = log2 max(D_PIX, airy, ew_s 2^-min(se, 0.5)) when an in-focus edge proof exists,
else the fallback own u_hat = b0 + b_Ln Ln + w . own z (fa_tile75, x_E; C = 0), Ln = clip(log2(sn_ref / s0), lo, hi) with
hi 2.09 (sn_ref 8.94). The rank logit = K (log2 3 - u_hat) with burst-centred C; inside a burst its order is the order of the
frame's own Stage-A sum (one-shot). Gap units used throughout: octaves of blur (S: |log2 S_a / S_b|; logit: |d logit| / K).

## 3. Measurements

### 3.1 Accuracy surface on the owner pairs (b_surface.py, m_ci.py; held out by scene)

S ranking, merged27, agreement % (pairs) by Ln band and gap (octaves), 1410 pairs with an S verdict (68 exact ties out):

| Ln band | 0-0.05 | 0.05-0.1 | 0.1-0.2 | 0.2-0.4 | 0.4-0.8 | 0.8-1.6 | > 1.6 | all [scene CI] |
|---|---|---|---|---|---|---|---|---|
| Ln < 0 (ISO < ~1600) | 59 (17) | 86 (7) | 86 (14) | 92 (26) | 100 (46) | 98 (53) | 100 (20) | 92.9 [87.8, 95.8] |
| 0-1 (1600-6400) | 56 (25) | 67 (18) | 62 (29) | 61 (71) | 78 (87) | 83 (89) | 100 (32) | 74.4 [68.8, 82.3] |
| 1-1.8 (12800) | 52 (23) | 45 (20) | 38 (34) | 48 (65) | 79 (63) | 86 (71) | 80 (35) | 65.6 [59.3, 72.5] |
| 1.8-2.3 (25600) | 42 (19) | 47 (30) | 54 (50) | 42 (57) | 71 (65) | 85 (73) | 83 (76) | 65.9 [59.8, 74.2] |
| > 2.3 (51200) | 55 (31) | 50 (26) | 45 (40) | 33 (43) | 25 (12) | 100 (3) | 68 (40) | 48.7 [38.6, 58.8] |

Logistic M1, logit P(agree) = |g| (b0 + b1 Ln), held-out log-loss gain over a constant +0.080 [+0.034, +0.128] nats/pair:
gap for 75 % agreement 0.37 octave at Ln 0, 0.57 at Ln 1, 1.25 at Ln 2, 5.4 at Ln 2.64 (ISO 51200): **S falls to a coin flip at
ISO 51200 for every gap the model produces**. merged28: b1 -0.71 [-1.38, -0.24]; 75 % gap 0.91 octave at Ln 2.64 (its 115 exact
ties at 27.9 are out of the fit).

Rank logit, merged27: b0 2.23 [1.69, 3.45], b1 +0.022 [-0.46, +0.34]; 75 % gap 0.49 octave at every Ln. Agreement 94.6 / 86.0 /
86.9 / 85.7 / 81.6 % in the same Ln bands (the fall comes from smaller gaps, not from lower accuracy at a given gap). merged28
identical within 0.2. M1 has the wrong shape for the rank (M2 intercept 0.72: even near-zero gaps agree about 2 in 3).

### 3.2 By level path (k_path.py; rescored at main, parity 0 of 869 frames)

| Ln band | edge path % of frames (m27 / m28 emul.) | S agreement edge-edge / edge-fallback / fallback-fallback (m27) | same, m28 | rank logit on fallback-fallback m27 / m28 |
|---|---|---|---|---|
| Ln < 1 | 79 / 66 | 83 / 91 / 31 (60 pairs) | 81 / 91 / 40 | 70 / 79 |
| 1 .. 2.09 | 55 / 34 | 71 / 88 / 27 (191) | 73 / 91 / 50 | 72 / 80 |
| > 2.09 (clip) | 18 / 11 | 92 / 70 / 36 (134) | 97 / 92 / 44 | 78 / 79 |

By ISO band the fallback-fallback S failure is a high-noise effect: below ISO 6400 those pairs are few and agree 72-92 % (13-26
pairs); at ISO >= 6400 merged27 29.0 % (372), merged28 45.2 % (614). Finer split at ISO >= 6400 (frame states of section 4):
merged27 fallback frames that use x_E with z_f < 3: 17.8 % on 264 pairs (inverted; the RAW Edge Width pin of 5bx); merged28
prior-only v prior-only 47.9 % (408 pairs, 115 exact ties), prior-only v fallback-with-fa_tile75 **32.6 %** (95): the median fill
of a withheld or missing reading outranks a frame whose own reading is low (a hidden credit). The rank logit on the same pairs:
69-92 %.

### 3.3 Card stacks: level side and an ISO ladder (d_stacks.py, e_ladder.py)

Sharp = Burst Octaves peak frame, soft = 4 or more frames past it; 44 stacks ISO 800-51200, 8 scenes (agent-inferred).

| ISO | AUC S sharp v soft | AUC own Stage-A | in-focus frames Sharp / Sharp+likely % | soft at Sharp+likely % |
|---|---|---|---|---|
| 800-3200 | 0.915-0.982 | 0.956-1.000 | 0 / 67-80 | 2-9 |
| 6400 | 0.960 | 0.976 | 25 / 88 | 4 |
| 12800 | 0.900 | 0.959 | 33 / 67 | 5 |
| 25600 | 0.962 | 0.928 | 25 / 88 | 4 |
| 51200 | **0.469** | 0.920 | 14 / 43 | 2 |

ISO ladder (same scene and focus step at every ISO; difference to the scene's ISO 1600-3200 stack at the same offset from the
peak): near focus (k -1..2) S bias +0.15 / +0.16 / +0.25 octave (noise reads sharper) with scatter 0.16-0.18 octave at 6400 /
12800 / 25600; at **51200 bias -0.99, scatter 1.24 octave** (4 of 7 in-focus frames on the fallback at S 16-18, very soft). Far
from focus scatter 0.27-0.79 octave. The in-focus frame at 51200 that reads soft has z_f 1.6-6.6; deep-defocus frames at 51200
show z_f median 2.36 (other ISOs 0.6-1.0): a positive G1 x G2 fine-band offset at ISO 51200 (shared noise; cause untested), so
the z_f >= 3 gate is marginal there.

### 3.4 The frame's own spread: quadrant replicates (f_quadrants.py, h_quad.py)

Every 480 px pair crop scored again as four 240 px quadrants (same pipeline, same registration). Per pair:
sigma_d = sd over quadrants of the quadrant gap / 2 (content common to both frames cancels in the gap). Synthetic check
(proto quadrant-spread, 150 trials per row; numerically checked): sigma_d is 0.7-0.85 of the Monte-Carlo truth while the reading
is unsaturated (read sd 5-40 DN), and **0.5-0.6 of it once the reading saturates** (34-75 % of trials at the table end): a
self-measured spread cannot see a reading that no longer responds to the image. That is exactly the 51200 fallback case
(sigma_d S 0.14 at 51200 against 0.19-0.22 at 6400-25600).

Median sigma_d (octaves): S 0.06-0.18 below ISO 6400, 0.22 / 0.19 / 0.21 / 0.14 at 6400 / 12800 / 25600 / 51200; rank logit 0.09-0.46
below 6400, 0.24 / 0.19 / 0.21 / 0.20. Calibration against the owner (t = |gap| / sigma_d):

| t | S agreement % (pairs) | rank logit agreement % (pairs) | Phi(t) |
|---|---|---|---|
| 0-0.5 | 52.5 (219) | 62.4 (109) | 0.60 |
| 0.5-1 | 50.0 (138) | 65.7 (102) | 0.77 |
| 1-1.645 | 55.8 (156) | 76.7 (129) | 0.91 |
| 1.645-3 | 69.7 (234) | 80.0 (235) | 0.99 |
| 3-6 | 76.3 (346) | 90.9 (309) | 1.00 |
| > 6 | 87.1 (317) | 97.5 (594) | 1.00 |

Inside the band the S order is a coin flip (Ln >= 1: 48.9 %, 364 pairs); outside it is still only 71 % at Ln >= 1: the rest of
the decision noise is model and content error (and owner variance), about 2-3 times sigma_d, not sampling noise.

### 3.5 The owner's own floor (j_retest.py)

| source | re-asked | same | flipped | cannot-tell involved |
|---|---|---|---|---|
| V2 designed repeats (sides swapped), < 1600 / 1600-5000 / >= 6400 | 9 / 5 / 1 | 4 / 2 / 1 | 2 / 0 / 0 | 3 / 3 / 0 |
| H pairs judged twice (first v last; not a designed retest), >= 6400 | 49 | 42 | 1 | 6 |
| C pairs judged twice, 1600-5000 / >= 6400 | 12 / 5 | 8 / 4 | 0 / 0 | 4 / 1 |

Plus the 2026-10-17 C rerate: 108 of 110 same (handoff note). On decided re-asks the owner flips 2-5 %; he answers cannot-tell
on 12-40 % of re-asks. His near-identical-H judgement is not a coin flip where it was re-asked (49 pairs; re-asks may be easier
pairs than average: unverified). There is no designed retest at ISO 51200 (one V2 repeat at >= 6400).

## 4. Mechanism (physical terms)

Three approaches were weighed.

| approach | what sets the band | predicted failure | verdict |
|---|---|---|---|
| A. Ln-indexed accuracy curve fitted on the owner pairs (P70-LOSO band) | a logistic fitted on held-out scenes | not per frame; one body; a constant set on labels; cannot see a frame with good edges at high ISO | check only |
| B. Ln-indexed table from the card ISO ladder (LADDER band) | label-free ladder scatter per ISO | one body, one lens, one content set; still not per frame | check only |
| C. per-frame evidence + self-measured spread (picked) | the frame's own detection SNRs, its quadrant spread, the shipped s_B, a stated false-call rate | spread blind to a saturated reading (handled by the evidence state); content heterogeneity inflates the per-frame range | recommended |

### 4.1 Level Evidence *(proposed)*: one state per frame, from the frame

- **measured**: u_abs from the RAW Edge Width path and the fine-band G1 x G2 detection SNR z_f >= 3 (the signal gate; null
  N(0, 1) checked in 5bx). sigma_u = the reading's own spread (block jackknife ew_se; for comparisons the quadrant sigma_d).
- **blur-evidenced**: no verified fine reading, but an in-focus version of the same frame WOULD have shown one: the expected
  fine-band SNR z_f_exp >= 3, estimated from the blur-invariant coarse band of the same cross spectrum extrapolated with the
  in-focus system MTF and the steepest plausible content slope (alpha_max 3.5, conservative). The frame is soft with
  confidence; level from the fallback with sigma_u = s_B (0.719 octave, the leave-one-burst-out residual of stage B, the constant
  behind K_SLOPE), shown as a range.
- **noise-limited** ("not measurable at this noise"): no verified fine reading and z_f_exp < 3: a sharp frame would look the
  same. No level, no S number; the frame stays ranked by its own Stage-A sum. This replaces today's prior-only S (b0 + b_Ln Ln,
  a noise penalty) and the median fill that credits withheld readings.

Synthetic check (proto level-evidence, 40 frames per row, alpha 2-3.5, contrast 0.05-0.3): read sd 2-40 DN: sharp frames
"fine seen" 0.90-1.00, blur-evidenced 0-0.03; soft frames blur-evidenced 0.70-0.82, noise-limited 0.15-0.23. Read sd 120 DN:
sharp 0.53 fine seen / 0.47 noise-limited / 0 blur-evidenced; soft 0.85 noise-limited. One sharp frame in 40 was called
blur-evidenced at 10 DN: alpha_max is not a hard bound.

Stage-1 proxy (no new reading; measured on the data): prior-only = not measured, no fa_tile75 tile, no x_E with z_f >= 3.
Pair frames: prior-only 2 % below ISO 6400, **50 % at ISO >= 6400**; card in-focus frames: 0 % up to 25600, 14 % at 51200
(43 % fallback). But card soft frames at ISO 800-1600 are prior-only 49-65 %: the proxy cannot tell "blurred" from
"noise-limited" (median z_m of those frames 17 at ISO 800, 7 at 1600, against 0.9 at 51200). The coarse-band z_f_exp test is what separates them;
it needs the coarse bins of the cross spectrum (raw_cx is stored in the RAW step rows since g20; not carried in pair scores).

### 4.2 Level range per frame

u_abs +- 1.645 sigma_u through S and the bands 74 / 45 / 28 gives the levels the frame can be at. Measured frames: sigma_u 0.03-0.27
(ew_se), mostly one level. Blur-evidenced frames: +-1.18 octave, typically "soft to very soft" (still confidently not sharp).
Shares (stage-1 proxy): pair frames with a range over three or more levels 13-18 %; range covering Sharp and Soft 6-12 %.

### 4.3 "About the same" for two frames

- S side by side (levels): about the same when either frame is noise-limited, or |log2 S_a / S_b| < 1.645 sigma_d (the pair's
  own quadrant spread; 1.645 = a 5 % one-sided false-order rate from measurement noise alone).
- Burst order: keep the rank (own Stage-A sum). Its accuracy does not fall with noise; pairs inside its own 1.645 sigma_d band
  still agree 68.8 % (not coin flips), so a noise band there would hide information. Show "close" only as a display hint if the
  owner wants one.

What the owner would see (information only; magpie does the concept views): the level, or "not measurable at this noise"
instead of a level and number; a range mark when the range spans more than one level; "about the same" between two frames
whose S gap is inside their band; the burst order unchanged.

## 5. Validation under the cannot-tell rule (g_stability.py)

Pairs inside a band count as cannot-tell (out of the count, as the owner's cannot-tell rows). Flips: validate.compare's rule;
top-5 = both frames in the baseline's (merged27 logit) top 5; 348 top-5 pairs. merged27 at main and the merged28 v1 cache.

Ranking by S (ties 0.5 in the rows without a band):

| Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline | cannot-tell (all / top-5) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| merged27 (baseline, no band) | 1008/1478 (68.20%) | 0 (0.00%) | 276/348 (79.31%) | 0 (0.00%) | 0 / 0 |
| merged28 v1 (no band) | 1004/1478 (67.93%) | 371 (25.10%) (+191, -180) | 275/348 (79.02%) | 6 (1.72%) (+3, -3) | 0 / 0 |
| merged27 + Q4 band (self-measured) | 710.5/912 (77.91%) | 0 (0.00%) | 183.5/210 (87.38%) | 0 (0.00%) | 566 / 138 |
| merged28 + Q4 band (self-measured) | not run (see section 9) | | | | |
| merged27 + EVIDENCE rule (prior-only or tie) | 544/670 (81.19%) | 0 (0.00%) | 234/277 (84.48%) | 0 (0.00%) | 808 / 71 |
| merged28 + EVIDENCE rule | 546/681 (80.18%) | 45 (6.61%) (+23, -22) | 235/277 (84.84%) | 1 (0.36%) (+1, -0) | 797 / 71 |
| merged27 + LADDER band (label-free, per ISO) | 609/720 (84.58%) | 0 (0.00%) | 135/142 (95.07%) | 0 (0.00%) | 758 / 206 |
| merged28 + LADDER band | 510/566 (90.11%) | 40 (7.07%) (+19, -21) | 137/146 (93.84%) | 1 (0.68%) (+0, -1) | 912 / 202 |
| merged27 + P70-LOSO band (pair-fitted, check) | 560/638 (87.77%) | 0 (0.00%) | 134/139 (96.40%) | 0 (0.00%) | 840 / 209 |
| merged28 + P70-LOSO band | 537/602 (89.20%) | 39 (6.48%) (+18, -21) | 151/162 (93.21%) | 1 (0.62%) (+0, -1) | 876 / 186 |

Ranking by the rank logit (p_blur3):

| Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline | cannot-tell (all / top-5) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| merged27 (baseline, no band) | 1282/1478 (86.74%) | 0 (0.00%) | 310/348 (89.08%) | 0 (0.00%) | 0 / 0 |
| merged28 v1 (no band) | 1281/1478 (86.67%) | 3 (0.20%) (+1, -2) | 310/348 (89.08%) | 0 (0.00%) | 0 / 0 |
| merged27 + Q4 band | 1048/1138 (92.09%) | 0 (0.00%) | 247/261 (94.64%) | 0 (0.00%) | 340 / 87 |
| merged28 + Q4 band | not run (see section 9) | | | | |
| merged27 + P70-LOSO band | 1026/1130 (90.80%) | 0 (0.00%) | 198/206 (96.12%) | 0 (0.00%) | 348 / 142 |
| merged28 + P70-LOSO band | 1031/1136 (90.76%) | 0 (0.00%) | 199/207 (96.14%) | 0 (0.00%) | 342 / 141 |

Who becomes cannot-tell, S ranking, merged27 + Q4 (agreement of the dropped and of the kept pairs, scene bootstrap 95 % CI):

| set | ISO band | pairs | cannot-tell % | dropped pairs agree % | kept pairs agree % |
|---|---|---|---|---|---|
| H | >= 6400 | 1108 | 40.6 | 49.3 [44.5, 55.6] (450) | 72.9 [67.4, 79.6] (658) |
| C | < 1600 | 113 | 34.5 | 66.7 [54.7, 75.9] (39) | 95.9 [92.3, 99.3] (74) |
| C | 1600-5000 | 136 | 15.4 | 64.3 [44.4, 81.0] (21) | 93.5 [86.6, 98.8] (115) |
| C | >= 6400 | 74 | 47.3 | 64.3 [63.3, 75.0] (35) | 71.8 [61.1, 76.2] (39) |
| P | all | 47 | 44.7 | 64.3 [53.7, 87.5] (21) | 92.3 [85.2, 100.0] (26) |
| all | < 1600 | 125 | 36.8 | 69.6 [59.1, 79.5] (46) | 96.2 [92.7, 100.0] (79) |
| all | 1600-5000 | 165 | 20.0 | 60.6 [47.4, 73.3] (33) | 93.6 [87.4, 98.4] (132) |
| all | >= 6400 | 1188 | 41.0 | 50.4 [45.6, 57.4] (487) | 72.9 [67.2, 79.1] (701) |

EVIDENCE rule, S, merged27 (merged28 within 1 point): cannot-tell 20.8 % below 1600 (all exact S ties, 50 %), 6.1 % at 1600-5000
(55 %), 65.0 % at >= 6400 (dropped pairs agree 57.4 [51.8, 65.6], kept 75.2 [66.5, 81.9]).
Rules rejected by the "not hiding errors" test: PATH-SIGMA and COMBINED (s_B on every fallback frame) drop 55-80 % of pairs whose
agreement is 61-77 % below ISO 6400; PATH-RULE (fallback v fallback = cannot-tell) on merged27 drops pairs that agree 41 % at
>= 6400 (inverted ones: it would hide the x_E pin defect). Rank-logit bands drop pairs that agree 68-74 %: no noise band for the
rank.

Reading: at ISO >= 6400 the self-measured band removes 41 % of the S pairs and those pairs are coin flips (50.4 %); below ISO 6400
it removes 20-37 % that still agree 61-70 %: there the band is wider than the owner's discrimination (sigma_d 0.06-0.18 octave
against the owner's ability to order pairs 0.1 octave apart at low noise). The band is honest at high noise and conservative at
low noise; the conservative part is the price of a band with no fitted constant.

Kill criteria for a build (pre-registered here): (1) dropped S pairs must agree <= 60 % (CI including 50 %) in the ISO >= 6400
band, on the validation pairs and on the next owner set; (2) noise-limited frames: their S pairs must agree within 50 +- 10 %, and
their rank-logit pairs must stay >= 70 % (if the rank also collapses, the state should withhold the rank too); (3) no
owner-sharp diag frame may become noise-limited at ISO <= 16000 (0031/0032/0348/1145/1343/2193/0491/0608/0609 are checks); (4)
card stacks: no in-focus frame below ISO 51200 noise-limited, no deep-soft frame (k >= 4) at ISO <= 3200 noise-limited.

## 6. The six top-5 flips (i_flips.py; renders `<magpie-data>/top5-flips/`)

| pair (set, ISO) | owner pick | S m27 | S m28 | S gap m27 / m28 (oct) | Q4 band m27 | P70 / LADDER band m28 | evidence states | rank logit agrees |
|---|---|---|---|---|---|---|---|---|
| 6251 v 6247 (H, 51200) | 6247 | 21.2 / 20.0 | 27.9 / 27.9 | 0.09 / 0.00 | 0.11 | 0.88 / 2.88 | prior, prior | yes |
| 6365 v 6369 (H, 51200) | 6365 | 22.1 / 25.7 | 27.9 / 27.9 | 0.22 / 0.00 | 0.12 | 0.66 / 2.88 | prior, prior | yes |
| 6367 v 6365 (H, 51200) | 6367 | 23.4 / 22.1 | 23.4 / 27.9 | 0.08 / 0.26 | 0.10 | 0.66 / 2.88 | partial, prior | yes |
| 6366 v 6365 (H, 51200) | 6366 | 22.3 / 22.1 | 22.3 / 27.9 | 0.01 / 0.33 | 0.15 | 0.66 / 2.88 | partial, prior | yes |
| 9751 v 9747 (C, 25600) | 9747 | 100.0 / 73.9 | 66.2 / 73.9 | 0.44 / 0.16 | 0.19 | 0.54 / 0.37 | partial, partial | yes |
| 0818 v 0827 (P, 1000) | 0827 | 21.8 / 23.0 | 34.1 / 19.8 | 0.07 / 0.79 | 0.20 | 0.24 / 0.37 | prior, partial | no (+0.07) |

Pairs 1-5: inside the P70 and LADDER bands of merged28; pairs 1-4 involve a noise-limited (prior-only) frame whose S 27.9 is the
noise prior plus a median fill. The owner's "too small to count" matches the measurement. Pair 6 is outside every band: at ISO 1000
the merged28 gate withholds 0818's x_E (z_f 0.30, a genuinely detail-free frame) and the median fill lifts its S from 21.8 to 34.1:
**a hidden credit for a withheld reading**, a merged28 defect to fix before merge (a withheld reading must not score better than a
measured low one; at low noise a z_f below 3 with the coarse band present is evidence of blur, section 4.1).

## 7. Side findings

- The fallback level at Ln above the clip (sn_ref > 8.94, about ISO 25600 and up) is outside stage B's fitted noise range while
  the Noise Ceiling cap sits at SN_MAX 13.11: frames between 8.94 and 13.11 are extrapolated without the mark.
- merged27's fallback with ungated x_E inverts the S order at ISO >= 6400 (17.8 %, 264 pairs); merged28's gate turns it into ties and
  coin flips (47.9 %), and creates the median-fill credit (32.6 %, 95 pairs; 19.4 %, 36 pairs).
- Fine-band G1 x G2 offset at ISO 51200 (deep-defocus z_f median 2.36): check the gate's null at 51200 (shared noise; in-camera
  processing at the top ISO is a guess, untested).

## 8. Open owner decisions

1. A noise-limited frame: show no level and no number (recommended), or show the fallback S greyed with the mark?
2. Range display: a range mark when the 90 % level range spans more than one level, or only when it spans Sharp and Soft?
3. "About the same" for S comparisons at the stated 5 % false-order rate (k 1.645), knowing it is conservative below ISO 6400 (it
   marks 20-37 % of low-ISO pairs that the owner still orders 61-70 % right)?
4. Keep the burst order free of a noise band (recommended by the data), or show a "close" hint?
5. Fix the merged28 median-fill credit (pair 6) before any merge of the Signal Gate.

## 9. What is derived, checked, cited, guessed

- Checked numerically: the quadrant-spread estimator against Monte Carlo (synthetic); the Level Evidence classification
  (synthetic); parity of the rescore with validate's cache (0 of 869); every pair and stack number above from the stored and
  re-scored readings.
- Derived: S gap in octaves = difference of max(0, e); rank-logit gap / K = d u_hat; the fallback prior u = b0 + b_Ln Ln; the
  sigma_u to level-range mapping.
- From the shipped model (not new constants): s_B 0.719 (K_SLOPE), the bands, D_PIX, the z_f >= 3 gate (5bx).
- Stated, not fitted: k 1.645 (5 % one-sided false-order rate); alpha_max 3.5 (steepest content slope seen, 5bm eye boxes).
- Unverified: z_f_exp on real frames (needs the coarse bins in the pair scores); merged28 sigma_d (the quadrant run on the sparrow-signal-gate worktree code first failed silently on a missing crxfast path, then was stopped unfinished at hand-back; script f_quadrants28.py, run with MAGPIE_CANON_CRXFAST and MAGPIE_SHARPLIB set); whether re-asked owner pairs are representative; the cause of the 51200 z_f
  offset.
