# Low-ISO RAW-path pair set: the pre-registered result (eagle, 2026-10-22)

Brief (magpie): the owner declared the Pair Rating of `lowiso-raw-2026-10-20` (tranches 1 + 2, 155 items, Rank mode) finished.
Run the pre-registered analysis once (notes/eagle/2026-10-20-lowiso-pairset.md section 4, KNOWLEDGE 5au; Amendment 1 in
notes/eagle/2026-10-21-pair-ranking-design.md section 6). Then a usable-data census, and one clearly labelled exploratory
add-on on Green Detail (GD) and Burst Octaves (BO) where the owner ties.

Labels:
- The owner's picks are **human** (scratch copy of `pairs-lowiso-state/picks.csv`, 1711 rows).
- Arm orders, GD, BO and the frozen J gap are machine output, with **no label**.
- The R pair-fit u used by stage B is **human-derived**, from the fit-set picks.
- No agent label is used anywhere in this note.

## 1. Answer

1. **Registered verdict: arm C (E_pj50, Exposure Tone + IJG JPEG q 50) passes rules 1-4 and the replace bound.**
   - Primary X - J on this set: -1.2 points, 95 % CI [-2.5, -0.0], 98.3 % CI [-2.8, +0.2].
   - The lower bound -2.8 is above the -3 bar, so the registered decision is **"C may replace the JPEG box"**.
   - **B (E_jx2)** passes rules 1-4 but misses the replace bound: 98.3 % lower bound -3.1.
   - **A (E)** fails rule 2 on the fit sets (+1.1 against a bar of +1.5), as was already known before the rating.
2. **Read the pass as a non-inferiority pass at a 3-point margin, not as equality.**
   - All three candidates score about 1.2-1.5 points *below* J on the population of all frame pairs.
   - Their 95 % CIs end at or just below 0, so J is very likely slightly better on never-fitted low-ISO field bursts.
   - C clears the bar by 0.2 points. Under a coarser scene-proxy bootstrap (44 clusters) its 98.3 % lower bound is -2.4, so it
     still passes.
   - The full-order secondary agrees: C -0.4 [-1.9, +1.1]. A3 does not fire.
3. **Unexpected: the shipped RAW Box S equals J on this set**, at +0.4 [-4.1, +5.1] (HT). All E arms trail S by about 1.6 points.
   - On the fit sets J led S by 2.3 points.
   - The premise of rule 2 (an RAW-only arm must beat S) does not repeat on fresh data.
   - S's CI is wide because the design did not enrich S-J discordant pairs.
4. **Exploratory: GD and BO are not supported as tie-breakers.**
   - On strict answers, GD trails J by 4.0 [-7.2, -1.1] points and BO trails J by 13.5 [-17.8, -9.4].
   - Both also lose in J's smallest-gap tertile (GD -7.4, BO -13.7).
   - "J, but GD / BO where the J gap is smallest" loses 2.2 / 4.0 points.
   - The owner's ties track the **J gap** (tie rate 32 % → 25 % → 13 % by tertile, AUC 0.63). They do not track the BO gap
     (AUC 0.50). Ties are information about the pair: a difference too small to see. They are not model noise.
   - Only 17 of the 300 ties are ordered by the owner's other answers. That is too few to test "give tied pairs to GD / BO order".

## 2. Census (owner picks, HUMAN; read with field/pairs.py `in_force`)

Read rules:
- Rows of the item's burst key, crop and part.
- `undo` drops the last judgement.
- `skip` / `unskip`: the last row per frame wins, and the pairs of a skipped frame are dropped.
- `motion`, `review` and mark rows are not judgements.
- Every row maps to a set item, and no row has another crop or part.

| unit | items | frames | answer rows | undo | answers in force | strict L/R | ties | tie % | motion-marked frames | skipped frames | preview skips | unratable | listed pairs | listed with a first answer | first strict | first tie | listed lost to a skip | Rank stop (recomputed) | review row |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 155 | 825 | 1408 | 29 | 1283 | 983 | 300 | 23.4 | 22 | 43 | 17 | 0 | 378 | 350 | 268 | 82 | 26 | 143 | 134 |
| field items | 154 | 813 | 1400 | 29 | 1275 | 975 | 300 | 23.5 | 22 | 43 | 17 | 0 | 370 | 342 | 260 | 82 | 26 | 143 | 133 |
| sweep item | 1 | 12 | 8 | 0 | 8 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 0 | 0 | 0 | 1 |
| tranche 1 | 7 | 37 | 23 | 0 | 22 | 20 | 2 | 9.1 | 0 | 4 | 0 | 0 | 16 | 15 | 15 | 0 | 1 | 1 | 7 |
| tranche 2 | 148 | 788 | 1385 | 29 | 1261 | 963 | 298 | 23.6 | 22 | 39 | 17 | 0 | 362 | 335 | 253 | 82 | 25 | 142 | 127 |
| ISO < 1600 | 155 | 825 | (all) | | | | | | | | | | | | | | | | |
| ISO 1600-5000 | 0 | | | | | | | | | | | | | | | | | | |
| ISO >= 6400 | 0 | | | | | | | | | | | | | | | | | | |

**Row kinds.**
- 80 motion rows: 51 set a mark and 29 clear one, leaving 22 frames marked at the end. Motion marks have no effect (A1).
- 43 skip rows: 26 in a review and 17 in a Preview.
- There are no `unratable` rows, so no burst was skipped whole.
- Every frame has EXIF ISO 100-1250, so the whole set is in the < 1600 band.

**Answers by role.**

| role | answers | ties |
|---|---|---|
| cover | 453 | 18.1 % |
| eig | 443 | 29.3 % |
| listed (rejudge) | 350 | 23.4 % |
| review | 37 | 16.2 % |

**Listed first answers by stratum.**
- Random stratum: 185 first answers, 20.0 % ties.
- Discordant stratum: 157 first answers, 28.7 % ties.
- The sizing note assumed 13 % and 21 %. The owner ties more than assumed in both strata.

**Who enters which estimator.**
- **Primary:** 134 of 154 field items have at least one strict first answer to a listed pair, giving 260 strict listed pairs.
- **Full-order secondary:**
  - 143 items reach the Rank stop when it is recomputed as `Burst.rank_done`.
  - 133 items have a review row.
  - 126 have both.
- **The sweep item never reached its Rank stop:** 8 answers, all listed.

**Per-item tie share** (152 field items with answers):
- Median 0.06, p75 0.29, p90 0.57.
- 3 items have every answer a tie.

## 3. Harness and reproduction

- Harness: the 5ar / 5at harness, unchanged. Term set T8+td, 1/sqrt row weights. Stage A and stage B are refit on H, C, P and R.
  Rules 1-2 use the LOSO fit; this set is scored with the all-rows fit.
- Inputs:
  - The fit-set cache is the 5ax / 5az cache.
  - The B and C readings of the low-ISO fit-set frames were rescored, because the 5at scratch had been deleted. The rescore
    used `2026-10-20-li-score.py` on C, P, R, V1 and V2 below ISO 1600: 42 bursts, 247 frames, about 2 min.
  - The J readings of the rescore equal the cache's on 245 of 247 frames.
- **The rules 1-2 numbers reproduce 5ar / 5at exactly** (262 pairs, 29 bursts):

| arm | fit < 1600 | minus J (rule 1) | minus S (rule 2) |
|---|---|---|---|
| J | 87.4 | - | +2.3 [-0.5, +5.0] |
| S | 85.1 | -2.3 | - |
| A = E | 86.3 | -1.1 [-3.7, +1.2] | +1.1 [-0.8, +2.9] |
| B = E_jx2 | 87.0 | -0.4 [-3.2, +2.5] | +1.9 [-0.5, +4.9] |
| C = E_pj50 | 87.8 | +0.4 [-2.5, +2.9] | +2.7 [+0.0, +5.5] |

- **Check:** the refit J orders 2309 of the 2323 selection pairs the same way as the frozen merged14 J. merged14 is the
  all-rows fit of this harness.
- 4 set frames lack an arm reading. They are dropped for every arm, as the builder's common frames were. No strict listed
  answer touches them.

## 4. Primary (pre-registered)

Estimator:
- Horvitz-Thompson ratio over the first answer of each listed field pair, with cannot-tell dropped.
- Weights are 1/pi from `lowiso-raw-2026-10-20-t2.selection.csv`.
- Paired on the pairs both arms order.
- Item (burst) bootstrap, 2000 draws.

Data: 260 strict pairs, 134 items. Owner picks **human**.

| arm | agreement (HT) | X - J, 95 % / 98.3 % CI | X - S | X-J discordant among the 260 |
|---|---|---|---|---|
| J | 82.9 [74.1, 90.1] | - | -0.4 [-5.1, +4.1] | - |
| S | 83.3 [75.1, 89.7] | +0.4 [-4.1, +5.1] / [-5.3, +6.5] | - | 71 |
| A = E | 81.7 [72.9, 88.8] | -1.2 [-2.5, +0.0] / [-2.7, +0.2] | -1.6 | 85 |
| B = E_jx2 | 81.4 [72.4, 88.6] | -1.5 [-2.8, -0.5] / [-3.1, -0.2] | -1.9 | 92 |
| C = E_pj50 | 81.7 [73.0, 88.8] | -1.2 [-2.5, -0.0] / [-2.8, +0.2] | -1.6 | 85 |

The observed CI half-width, about 1.25 points, matches the simulated 1.15-1.34 of the t2 design.

## 5. Rules

| arm | rule 1 | rule 2 | rule 3 (this set) | rule 4 (cited 5ar / 5at) | 98.3 % lower bound | replace |
|---|---|---|---|---|---|---|
| A = E | pass (-1.1) | **FAIL** (+1.1 < +1.5) | pass (-1.2) | pass (+0.003) | -2.7 | no |
| B = E_jx2 | pass (-0.4) | pass (+1.9) | pass (-1.5) | pass | **-3.1** | no |
| C = E_pj50 | pass (+0.4) | pass (+2.7) | pass (-1.2) | pass (+0.004) | -2.8 | **yes** |

Three-line verdict per rule:
- **Rule 1** (fit sets, X - J: CI not entirely below 0 and point >= -1.5): A, B and C pass.
- **Rule 2** (fit sets, X - S >= +1.5): A fails and is out; B and C pass.
- **Rule 3** (this set, primary point >= -3): A, B and C pass (-1.2 / -1.5 / -1.2).
- **Rule 4** (low-ISO sweeps, Spearman X - S >= -0.01): all pass, cited from 5ar / 5at. The fit sets and the sweeps are
  unchanged, so it was not rerun.
- **Replace** (rules 1-4 and the rule-3 Bonferroni 98.3 % lower bound > -3): **C only** (-2.8). B misses by 0.1.

## 6. Secondary estimators

Registered:

| estimator | A - J | B - J | C - J | S - J | pairs |
|---|---|---|---|---|---|
| unweighted, asked field pairs | -6.5 [-13.0, +0.4] | -8.5 [-14.3, -2.7] | -6.5 [-13.1, +0.0] | -3.5 [-10.8, +3.6] | 260 |
| random stratum alone | -0.7 [-5.3, +4.0] | -4.1 [-10.7, +2.0] | -2.7 [-7.6, +2.2] | +1.4 [-3.9, +6.2] | 148 |
| sweep item alone | 0 | 0 | 0 | 0 | 8 (all arms agree on all 8) |
| full order (A2), all field items, 143 stopped | -0.9 [-2.1, +0.4] | -0.9 [-2.5, +0.6] | -0.4 [-1.9, +1.1] | -0.3 [-2.3, +1.6] | 900 decided (48 % of scored, 24-31 % of X-discordant) |
| full order without tranche-1 items | -0.9 | -0.9 | -0.4 | -0.3 | 900 |

Not registered, for reading only:
- The discordant stratum alone: A -14.3, B -14.3, C -11.6. On pairs where an arm and J disagree, J is right on about 57-62 %.
- Tranche 2 only, HT: A -1.3, B -1.6, C -1.3.

A3 (full-order point below -3 while the primary passes): **not triggered** for any arm.

The unweighted rows read the enriched discordant stratum, so they are much larger than the population difference. They estimate
another quantity.

## 7. Sensitivity checks (not registered; `proto/2026-10-22-lr-checks.py`)

- **Scene-proxy bootstrap.** Clusters are items of one camera folder whose first frames are within 60 file numbers (44
  clusters). Primary C -1.2 [-2.2, -0.2], 98.3 % lower bound -2.4; B lower bound -3.4; A -2.6. The verdict is unchanged.
- **Listed pairs lost to a skip put back** (26 pairs): C -1.1, 98.3 % lower bound -2.6; B -3.0; A -2.6. Unchanged.
- **Full order with the page's review row as the stop** (133 items): A -1.0, B -1.4, C -0.5. Unchanged.
- **GD / BO computation.** GD and BO of this run equal the page's stored `pair_scores.json` exactly on all 11 bursts the page
  scored.

## 8. EXPLORATORY (post hoc; does not change or replace the registered verdict)

Scope and definitions:
- All in-force answers of the field items: 1261 pairs, 152 items, 296 ties.
- J gap is |dC_J| of the selection table: the shipped merged14, frozen and label free.
- GD and BO are measured on the item's crop exactly as the Pair Rating page measures them.
- Item bootstrap. About 20 comparisons, so read single CIs with care.

**X1. Tie rate by gap tertile.**

| gap | smallest | middle | largest | AUC (small gap → tie) |
|---|---|---|---|---|
| J | 32.3 % [26.6, 37.9] | 24.8 % | 13.3 % [7.9, 19.3] | 0.631 [0.579, 0.684] |
| GD | 27.3 % | 25.0 % | 18.1 % | 0.565 [0.511, 0.631] |
| BO | 25.2 % | 20.2 % | 25.0 % | 0.502 [0.445, 0.562] |

- Median J gap is 0.49 on tied pairs against 0.92 on strict pairs.
- **The owner ties where J predicts a small difference.** A tie measures the pair (a difference under the owner's
  visibility), not the model's error. BO's gap carries no information about ties.

**X2. Agreement with strict answers** (965 pairs).

| rows | J | GD | BO | GD - J | BO - J |
|---|---|---|---|---|---|
| all strict | 78.8 | 74.7 | 65.3 | -4.0 [-7.2, -1.1] | -13.5 [-17.8, -9.4] |
| J gap tertile 1 (285) | 63.5 | 56.1 | 49.8 | -7.4 [-14.7, +0.4] | -13.7 [-21.7, -5.3] |
| J gap tertile 2 (316) | 77.5 | 73.7 | 63.0 | -3.8 | -14.6 |
| J gap tertile 3 (364) | 91.8 | 90.1 | 79.4 | -1.6 | -12.4 |
| item tie share low (294) | 79.3 | 79.3 | 70.7 | +0.0 | -8.5 |
| item tie share mid (355) | 84.5 | 78.0 | 69.0 | -6.5 | -15.5 |
| item tie share high (316) | 71.8 | 66.8 | 56.0 | -5.1 | -15.8 |

- J's agreement falls in high-tie items, and so does GD's and BO's.
- Neither GD nor BO gains on J where the pairs are close or where the owner ties often.

**X3. Tie-breaker rule fixed in advance** (no tuning): J, but GD or BO in the lowest-tertile J gap.
- With GD: -2.2 [-4.5, +0.1] against J.
- With BO: -4.0 [-6.5, -1.7] against J.
- **Not supported.**

**X4. Owner ties that the owner's other answers order.**
- Method: a Davidson fit without the tie, counting a tie as ordered when P >= 0.9.
- Only 17 of the 300 ties are ordered.
- Agreement with that order: J 52.9 %, GD 64.7 %, BO 58.8 %. Every CI spans roughly 30-85 %.
- **The data cannot support "give tied pairs to GD / BO".** Most ties are close pairs that the rest of the owner's ranking
  also leaves unresolved.

**Reading.**
- A cannot-tell is a measurement of the pair: the difference is under the owner's visibility.
- In scoring, a tie should be neither a loss nor a coin flip for a model. If anything, it argues for an abstention band on a
  small model gap (as 5av found: abstaining by |du| matches the model).
- GD / BO do not resolve the pairs J finds hard; BO in particular is weak at low ISO on these AF-box crops.

## 9. Deviations from the registration

1. **AF-box-region secondary (et-afbox style) not run.** It needs every arm rescored on the camera AF box region instead of the
   judged crop. The crop is pinned on the reference's AF box. It can be run on request (about 10 min).
2. **Rule 4 is cited, not rerun.** The fit sets and the sweeps are unchanged. Rules 1-2 were rerun and reproduce 5ar / 5at
   exactly.
3. **The B / C fit-set readings were rescored**, because the 5at cache had been deleted. Code and inputs are the same, and the
   reproduction is exact.
4. **The Rank stop for A2 is recomputed from the picks** (`Burst.rank_done` logic, the set's frames taken as registered): 143
   items. The page's review rows give 133; the sensitivity in section 7 uses them.
5. **Frames lacking any arm reading are dropped for every arm** (4 frames, no strict listed answer affected).
6. **Bootstrap unit.** As registered, it is the item (burst). The scene-proxy run is reported beside it, because RULES.md asks
   for scenes.

## 10. Checked, derived, guessed

- **Checked numerically:**
  - the reproduction of rules 1-2;
  - refit J = frozen J order;
  - GD / BO equal to the page;
  - the census read rules (field/pairs.py `in_force`);
  - the sensitivities in section 7.
- **Derived:** the HT estimand and d = q (1 - 2 pi), as in 5au.
- **Inferred:**
  - that the J lead comes from close discordant pairs (from the strata tables);
  - the scene proxy (file-number gaps).

## 11. Files and rerun

Prototypes (PROTOTYPE, not runtime code):
- `notes/eagle/proto/2026-10-22-lr-eval.py`: census, harness, primary, secondaries, rules, exploratory.
- `notes/eagle/proto/2026-10-22-lr-gdbo.py`: GD / BO on the item crops, as the page computes them.
- `notes/eagle/proto/2026-10-22-lr-checks.py`: the checks of section 7.

Rerun (work folder W in scratch; set `MAGPIE_REPO` to the checkout, `M14_TERMS=T8+td`, `M14_WEIGHT=sqrt`):
1. Copy into `W/in`:
   - `picks.csv`, `pair_scores.json` and `pair_parts.json` from the state folder;
   - the t2r set, the t2 selection csv;
   - `eagle-lowiso/scores.json` as `t1_scores.json`;
   - `eagle-lowiso/t2/scores.json` as `t2_scores.json`.
2. Copy the eagle-pushpull cache into `W/pp`: `scores.json`, `frames_u.csv`, `rate-2026-10.json`, `picks/H`, `picks/R` and `live/`.
3. Run `li-score.py` on C, P, R, V1 and V2 with `--iso-max 1600 --arm-iso-max 1600`, output `W/fitarms/scores_lo.json`.
4. Run `lr-gdbo.py --part 0/2` and `--part 1/2`.
5. Run `lr-eval.py --work W --out result.md`, then `lr-checks.py --work W`.

Total about 10 minutes on 4 cores.
