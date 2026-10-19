# Pair Rating: rank whole bursts (eagle, 2026-10-21)

Brief (magpie, from the owner: "We need more pairs per burst, all of them. Every image needs to be reviewed and at least one
pair needs to be with it. The rankings are all over the place and I have to re-rate them all the time."): redesign how the
Pair Rating page picks pairs so that whole bursts of 3 to 60 frames get a consistent ranking.

Labels:
- The owner's picks of sets H, C, P and R (scratch copies) are **human**. They were read for the consistency numbers and the
  owner model only. Nothing was fitted to a score.
- The low-ISO picks (`pairs-lowiso-state/picks.csv`) were **not read**. The low-ISO set file and its selection table are
  machine output and agent selection, with no label.
- Every simulated answer comes from a model of the owner, not from the owner.

## 1. Answer

1. **Method: a Rank mode.** Use one Davidson Bradley-Terry fit per burst; ties are the owner's "cannot tell".
   - **Coverage:** first, a random spanning path through the frames (n - 1 pairs). Every frame is in a pair, the comparison
     graph is connected, and no model orders the frames.
   - **Pair choice:** then, one at a time, the pair with the largest expected information gain (EIG). Only pairs never asked
     before and not implied by the fit qualify. A pair is implied when the posterior gives its order with probability 0.95
     or more.
   - **Stop:** the burst ends when every adjacent pair of the inferred order is resolved (P >= 0.9) or was answered directly.
     It also ends when the budget of n log2 n answers is spent.
   - **No re-asks:** the same pair is never asked twice.
   - **What the owner sees:** progress while rating, and the inferred order only once the burst is done (section 5).
2. **Why the current system feels "all over the place".** The owner is consistent; the pair choice is the problem.
   - Owner cycles: 1.4 % of fully answered triads on H, 0 of 90 on C, 7.1 % on R (the older, darker crops).
   - Gap Pairs asks 6 pairs per burst. On a simulated 12-frame burst it leaves 6.7 frames never shown, and the order it
     yields has a Kendall tau of 0.48 with the truth.
3. **Rank against a sort and against the current modes** (simulated, owner model fitted on the owner's picks):
   - **Rank mode:** about 0.4 frame pairs per burst in the wrong order among the pairs the owner can see (vis_err) at 8 to 30
     frames.
   - **Merge sort:** about the same number of answers, but 0.6 (8 frames), 1.4 (12), 4.7 (20), 11 (30) and 42 (60) such errors.
     One noisy answer misplaces a frame for good.
   - **Gap Pairs:** 2.8, 6.8 and 17 such errors at 8, 12 and 20 frames.
   - **Classic:** about twice the answers of Rank mode for the same accuracy, with 1.5 to 8 re-asks per burst.
4. **Low-ISO test.** Full-burst ranking fits the pre-registered set (the estimand is unchanged), but it does **not** sharpen
   the arm difference.
   - The simulated 95 % CI half-width is 1.21 to 1.32 points with ranking (about 1410 answers), against 1.17 to 1.21 with the
     370 listed pairs alone.
   - The reason: the pairs where the arms disagree are close pairs, and a ranking mostly leaves those undecided.
   - Recommendation: keep the pre-registered HT primary, ask the listed pairs first, and add the full-order estimator as a
     secondary. The amendment is in section 6.
5. **Repeats.** No consistency checks inside a burst.
   - The owner gives the same answer to a repeated pair 97 to 98 % of the time on H and C.
   - In simulation, 5 % repeats cost answers and did not lower vis_err.

## 2. The problem, stated

- **Quantity:** the owner's sharpness order of the n registered frames of one burst, with ties where the owner cannot see a
  difference.
- **Observation model:** a shown pair (i, j) yields "i sharper", "j sharper" or "cannot tell". Their probabilities depend
  only on d = t_i - t_j, Davidson (1970):

      P(i) = 1 / (1 + e^-d + nu e^-d/2),   P(tie) = nu / (e^(d/2) + e^(-d/2) + nu)

- **Lapse:** an optional rate eps of random clicks on either side.
- **Known per burst:** nothing about t. The design forbids priors from our own scores (EZ-Sort's pre-ordering is excluded).
- **Prior:** t ~ N(0, 5^2), as `PRIOR_SD` in `field/pairs.py`.
- **Posterior:** Laplace (the MAP by Newton steps with the exact Hessian, the covariance from the inverse Hessian), refitted
  after every answer. This is a full update in ASAP's sense, not an online one, and it is cheap for n <= 60.
- **"Visible" pairs:** pairs whose true gap makes the owner pick the sharper frame with probability >= 0.8. Under nu = 0.6
  that is d >= 2.52. The tables score errors on those pairs (vis_err), because pairs closer than that cannot be ordered by
  any method from this owner's answers.

## 3. Sources checked

**Hybrid-MST** (Li, Mantiuk, Wang, Ling, Le Callet, NeurIPS 2018, arXiv 1810.08851; read in full).
- Model: Bradley-Terry with an MLE and a Gaussian approximation N(s_hat, Sigma_hat).
- EIG: the expected KL divergence on the pair difference s_ij only (eq. 4-6), by Gauss-Hermite quadrature with 30 points.
- Pair choice: the global maximum of EIG ("GM") while the comparisons number at most one standard trial, n(n-1)/2. After
  that, a minimum spanning tree with weights 1 / EIG as a batch of n - 1 pairs.
- Results: GM beats MST below one standard trial; MST is more robust with many observer errors.
- **Correction to the brief.** The MST is not a coverage device for small budgets. Our budgets are 0.3 to 0.7 standard trial
  (n log2 n / (n(n-1)/2) = 2 log2 n / (n - 1)), so Hybrid-MST runs in GM mode there, which is plain EIG. Coverage has to be
  added; here it is the random path.
- The paper has no ties. Its EIG extends directly to three outcomes (section 4).

**ASAP** (Mikhailiuk, Wilmot, Perez-Ortiz, Yue, Mantiuk, arXiv 2004.05691; read).
- Model: Thurstone case V with a TrueSkill-style factor graph and expectation propagation.
- EIG: the full posterior update for each candidate pair. ASAP-approx uses an online (ADF) update instead.
- Cost savings: EIG evaluated only for pairs that are close on the scale ("selective EIG"), and MST batches.
- Results: on simulations and on LIVE / VQA, ASAP is best, ASAP-approx and Hybrid-MST are roughly equal, and Crowd-BT and
  HR-active are worse.
- Their own caution: "For SROCC, EIG-based methods do not show a clear advantage over sorting methods" in simulation (EIG
  optimises the scale RMSE). Our simulation, with a noisier owner and fewer answers, finds a clear advantage on visible-pair
  errors (section 7).

**Mohammadi and Ascenso, "Evaluation of sampling algorithms for a pairwise subjective assessment methodology"** (arXiv
2311.06093; read).
- HR-active leads on SROCC at small shares of pairs; ASAP and Hybrid-MST lead as the share grows.
- The Swiss design is close to random sampling.
- Only a share of all pairs is needed for reliable scores.

**Monte Carlo Sort** (Smith, arXiv 1612.08555, 4 pages).
- Keeps a set of plausible orders and asks the most informative comparison.
- Only the abstract was checked; it gives no numbers. Not used.

**EZ-Sort** (Park, Chung, Jang, 2025, arXiv 2508.21550).
- CLIP pre-ordering, then an uncertainty-guided merge sort; 90.5 % fewer annotations than exhaustive comparison at n = 100.
- Its pre-ordering is excluded here: a model order would decide which pairs are never asked, and their labels would then
  come from the model.

**Sorting** in general: n log2 n answers, but no evidence is combined. A single wrong answer at a merge moves a frame
permanently (section 7, the sort rows).

**Verdict per claim of the brief:**
- "Hybrid-MST uses an MST so every item is compared": **wrong for our budgets** (see above).
- "ASAP is best on LIVE": confirmed (ASAP's own paper).
- "ASAP-approx is cheaper": confirmed; it is the online update.
- MC Sort: plausible, untested here.
- EZ-Sort pre-ordering: correctly excluded.

## 4. Model and fit, from the owner's picks

Proto `proto/2026-10-21-pr-consistency.py`. Read rules as `field/pairs.py` `in_force`; the owner's exclusions in C and P are
dropped.

| set | bursts | judgements in force | ties | repeated frame pairs: same / flip / decided vs tie / tie-tie | triads with 3 decided edges | cycles |
|---|---|---|---|---|---|---|
| H | 22 | 1781 | 4.0 % | 42 / 1 / 4 / 2 | 418 | 6 (1.4 %) |
| C | 38 | 490 | 6.5 % | 149 / 3 / 6 / 1 | 90 | 0 |
| P | 12 | 79 | 15.2 % | 7 / 0 / 0 / 0 | 10 | 0 |
| R | 46 | 2628 | 13.2 % | 49 / 14 / 18 / 7 | 798 | 57 (7.1 %) |

Notes on the table:
- **Where the repeats come from.** Most C repeats are the bulk restart of 2026-10-17: the same pairs asked again after a
  `rerate`. The R repeats are the classic mode's `MAX_PAIR 2` repeats, which go to close pairs, hence more flips.
- **Restarts in C:** 32 of 38 bursts have one `rerate` row; that is the bulk mode change, not a per-burst complaint. One
  burst has 3.
- **Reviews:** C, 7 of 41 reviews marked frames out of place; P, 1 of 9.

**Owner model.** nu and eps were pooled over all bursts by Laplace evidence, with the strengths free per burst.
- Best: **nu = 0.6, eps = 0**. The runtime `NU` is 1.0.
- Posterior-predictive check (strengths drawn from each burst's posterior, the same pairs answered again by the model):

| | predicted | observed |
|---|---|---|
| triad cycles | 5.2 % | 4.8 % |
| flips of decided repeats | 19 % | 14 % |
| decided against cannot-tell | 23 % | 16 % |
| cannot-tell share | 11.8 % | 9.3 % |

- A lapse of 3 to 6 % makes the check worse (cycles 6.4 to 7.6 %). The owner is, if anything, slightly less noisy than the
  model, so the simulation is conservative.

**Truth templates.** The 47 bursts with at least 3 answers per frame (R 38, H 7, C 2) give the strength vectors the simulation
draws from.
- Within-burst strength sd: median 3.7.
- Gaps between adjacent frames: quartiles 0.21 / 0.61 / 1.37 logit.
- So half the neighbours in a burst are closer than the owner can reliably see.

**EIG**, proto `proto/2026-10-21-pr-lib.py`, `eig_pairs`.
- Definition: I(y; d_ij) = H(E_d p(y|d)) - E_d H(p(y|d)), with d ~ N(m_ij, s_ij^2) from the Laplace posterior and three
  outcomes. It is Hybrid-MST eq. 6 with the Davidson outcome law.
- Quadrature: 24 probabilists' Gauss-Hermite nodes.
- Checked numerically: m 0.5, s 1.2 gives 0.08072 nats by quadrature against 0.08044 by Monte Carlo (400k draws).
- Checked numerically: the vectorised Davidson fit equals `fit_bt` to 1.6e-15 on random data.

## 5. The sampler and what the owner sees

**Rank mode, per burst** (`RankSampler` in the proto; constants as recommended):
1. **Coverage:** shuffle the usable frames with a seed derived from the burst key (crc32), then ask frame k against frame k+1
   of the shuffle, n - 1 pairs.
   - Coverage costs nothing extra: pure EIG also showed every frame, at the same answer count (rank-0 rows).
   - The path is kept because it guarantees the owner's rule ("every image at least one pair") and connects the graph from
     the start.
2. **Fit:** the Davidson MAP with `RANK_NU = 0.6`, `PRIOR_SD = 5`, no lapse (`fit_bt` with `nu=RANK_NU`).
   - A fit with an assumed 3 % lapse (EM) changed nothing when the owner has no lapse.
   - It helped when the simulated owner had a 5 % lapse: vis_err 0.93 against 1.30 at n = 20.
   - Kept as an option, not the default.
3. **Next pair:** the largest EIG among the pairs never answered, never queued, and with max(P_ij, P_ji) < `P_IMPLY` = 0.95.
   - A cannot-tell is an answer: the pair is not asked again; the tie pulls both strengths together.
   - A contradiction is never re-asked. The EIG then favours a third frame that bridges the two.
4. **Stop:** when every adjacent pair of the current order (posterior means) has P >= `P_RESOLVED` = 0.9 or was answered
   directly. Also when no allowed pair has EIG >= `EIG_MIN` = 0.02 nats, or at `ceil(n log2 n)` answers (never fewer than n).
   - The variant "or the expected number of visible errors < 0.5" stopped after the path on 3 to 5 frames (tau 0.60 at n = 3).
     Rejected.
5. **Queue:** pairs after the coverage depend on the last answer, so the queue ahead holds at most one EIG pair, chosen with
   the queued pairs counted as asked.
   - A queued pair that the new answer makes implied, or that comes after the stop, is dropped unseen.
   - The path pairs may be queued freely.

**What the owner sees** (recommendation):
- **While rating:** no order, no scores, no fitted numbers (blind, as now).
  - One progress line in the activity area: "Frames seen k of n, then answers a of at most c".
  - Showing the running order would anchor the next answers toward it. That would make the order look consistent without
    making it right.
- **When the stop fires: "Burst done".** Then the existing review grid with the owner's own order (`by=you`). Frames whose
  adjacent step is below 0.9 and were answered "cannot tell" are shown as a tied group ("about equal").
  - Marking a frame out of place asks up to 2 extra EIG pairs that involve that frame (role `review`), never a re-ask of an
    answered pair and never a restart.
- **Rerate:** stays behind its two-click confirm for normal sets. It is disabled for sets with a `prereg` block.
- **Set list:** per burst "done", "a answers" or "not started", so the owner sees what is left.

**Expected answers per burst** (simulation, final rule, owner model from section 4):

| frames n | 3 | 4 | 5 | 6 | 8 | 12 | 20 | 30 | 45 | 60 |
|---|---|---|---|---|---|---|---|---|---|---|
| Rank mode, mean answers (p90) | 2.7 (3) | 4.9 (6) | 7.5 (9) | 10.2 (12) | 16.1 (18) | 32.1 (36) | 76.5 (87) | 144 (148, cap) | 248 (cap) | 355 (cap) |
| n log2 n | 4.8 | 8 | 11.6 | 15.5 | 24 | 43 | 86 | 147 | 247 | 354 |
| merge sort, mean answers | 2.6 | 4.7 | 6.9 | 9.6 | 15.5 | 28.8 | 60.9 | 107 | 186 | 269 |
| answers per frame (Rank) | 0.9 | 1.2 | 1.5 | 1.7 | 2.0 | 2.7 | 3.8 | 4.8 | 5.5 | 5.9 |

From 30 frames the cap binds. A burst of 45 to 60 frames can take a smaller cap, n log2 n - n ("rank-eq" rows): 203 and 295
answers, vis_err 1.6 and 3.0, against the sort's 18 and 42.

## 6. The low-ISO pre-registered set

**Compatibility.**
- Same estimand. The 5au primary estimates the difference X - J over all frame pairs of the field items, against the
  owner's judgement, reweighted from the listed asks by Horvitz-Thompson. A full ranking labels every pair of an item with
  weight 1, so it targets the same population of pairs, with labels from the fitted order instead of one answer each.
- No arm-dependent selection. The rank sampler never reads an arm. When the listed pairs are asked first, their choice
  depended on the arms (the discordant stratum), but the choice depends only on fixed covariates, never on unobserved answers.
  The likelihood-based fit stays valid: the design is ignorable for the fit.

**Precision** (proto `proto/2026-10-21-pr-lowiso-ci.py`, on the real t2 design).
- Setup: 154 field items, 813 frames, 2257 scored pairs, 370 listed. The truth is built from the mean of the four arms' C
  plus noise, so no arm is favoured; J agrees with the simulated owner on 0.81 of the decided random-stratum answers (5au:
  0.80). 40 replications.

| design | answers | E: mean, CI half-width | E_jx2 | E_pj50 |
|---|---|---|---|---|
| truth-sign difference (all pairs) | | +0.88 | +0.70 | +0.67 |
| HT on listed pairs (pre-registered) | 370 | +0.68, 1.17 | +0.51, 1.21 | +0.48, 1.20 |
| full order, ranking only | 1409 | +0.56, 1.25 | +0.46, 1.32 | +0.48, 1.25 |
| listed first, then ranking: HT | 1469 | +0.68, 1.17 | +0.51, 1.21 | +0.48, 1.20 |
| listed first, then ranking: full order | 1469 | +0.57, 1.21 | +0.47, 1.28 | +0.37, 1.23 |

- Coverage of the truth-sign difference: 0.90 to 0.97.
- **Full ranking costs about 4 times the answers for no gain in precision on the arm difference.** The discordant pairs are
  close pairs. The HT design asks them directly; a ranking leaves most of them undecided (P < 0.9).
- Hence the recommendation: if the owner rates the low-ISO set in Rank mode (for consistency of the owner's own work, or because the
  page is one mode), keep the listed pairs first and the HT primary unchanged.

### Amendment 1 to the pre-registration (2026-10-20-lowiso-pairset.md, section 4)

Fixed 2026-10-21, before any answer of the set is read. The 16 tranche-1 answers exist in the set's state folder; no agent has
opened them. The amendment does not depend on their content.

**A1. Collection.**
- Every item of `lowiso-raw-2026-10-20-t2.json` (field items and the sweep item) may be rated in Rank mode.
- First the item's listed pairs (`ask`), in the listed order, exactly as now: a listed pair is asked even when earlier
  answers imply it, and a listed pair answered before this amendment is not asked again.
- Then the Rank-mode ranking over the same frames, with the frozen constants: `RANK_NU` 0.6, no lapse, `PRIOR_SD` 5,
  `P_IMPLY` 0.95, `P_RESOLVED` 0.9, `EIG_MIN` 0.02, cap ceil(n log2 n) answers beyond the listed ones, and the coverage path
  seeded from crc32 of the item's burst key. Its path pairs already answered are skipped.
- The review shows only the owner's own order (`by=you`); the Burst Octaves and Fusion orders are not offered for this set.
- Skip marks remove a frame as now. Motion marks are recorded and have no effect.
- `rerate` is refused for this set. `undo` of the last answer stays.

**A2. Estimators.**
- **Primary: unchanged.** The HT ratio estimator of section 4 on the first answer of each listed pair (cannot-tell dropped),
  with the same inclusion probabilities, harness and bootstrap.
- **New secondary, the full-order difference.**
  - For each field item that reached the Rank-mode stop, fit the Davidson posterior (constants of A1) on all its answers in
    force: listed, tranche-1 and Rank-mode answers.
  - A scored pair of the selection table is decided when max(p_ab, 1 - p_ab) >= 0.9, labelled with the more probable side;
    the rest are undecided and dropped from both arms (as a cannot-tell).
  - d_X = sum over decided pairs of (a_X - a_J) / number of decided pairs, pooled over items, every pair weight 1.
  - Paired; item bootstrap, 2000 draws; 95 % and 98.3 % CI.
  - Reported with the share of decided pairs, overall and among the X-discordant pairs.
- **Further secondaries:** the full-order difference without the tranche-1 items; the sweep item alone, as before.

**A3. Rules.**
- Rules 1 to 4 and "replace" are unchanged and read the primary.
- The full-order secondary is reported next to it.
- If its point estimate is below -3 while the primary passes, the report says so, and the decision goes to magpie and the
  owner before any change ships.

**A4. Ties.**
- In the fit, a cannot-tell is a Davidson tie: it pulls the two frames together and is never re-asked.
- In the primary, a cannot-tell answer to a listed pair is dropped, as pre-registered.
- In the secondary, a pair left under 0.9 is undecided and dropped.

**A5. The 16 tranche-1 answers.**
- Kept as they are, in force under their burst keys, crops and parts.
- They are the HT answers of their listed pairs and evidence in their items' fits.
- They are not re-asked, not re-rated, and not read before the end.

**A6. Incomplete rating.**
- Primary: every answered listed pair counts, as before.
- Secondary: only items whose Rank-mode stop fired.
- Items started but not finished are counted and reported, not read for anything else.

**A7. Unchanged:** arms, harness, "never fitted", read once after the owner finishes.

## 7. Simulation

Proto `proto/2026-10-21-pr-sim.py`; summaries `sim-main.log`, `sim-var.log` and `sim-final.log` in the scratch folder.
- **Truth:** drawn from the 47 templates. A subset of a template's frames, or with replacement plus N(0, 0.3) jitter above
  its size.
- **Owner:** Davidson nu 0.6, eps 0.
- **Machine score** for the two current modes: truth + N(0, (0.6 sd)^2).
- **Replications:** 200 bursts per size up to 12 frames, 80 at 20 and 30, 30 at 45 and 60.

**Columns of the table below:**
- answers;
- re-asks;
- tau-b against the truth;
- vis_ok: the share of visible pairs in the right order;
- vis_err: the visible pairs in the wrong order, per burst;
- keeper: the top frame is the true best or invisible from it;
- unseen: frames never shown;
- dec / dec_acc: the share of pairs the fit decides at P >= 0.9, and their accuracy.

| n | method | answers | re-asks | tau | vis_ok | vis_err | keeper | unseen | dec / dec_acc |
|---|---|---|---|---|---|---|---|---|---|
| 8 | gap6 (current Gap Pairs) | 6.0 | 0 | 0.48 | 0.839 | 2.79 | 0.98 | 2.6 | 0.09 / 0.96 |
| 8 | classic (approx.) | 29.4 | 1.49 | 0.77 | 0.989 | 0.20 | 0.97 | 0 | 0.62 / 0.98 |
| 8 | merge sort | 15.5 | 0 | 0.69 | 0.962 | 0.61 | 0.95 | 0 | 0.55 / 0.96 |
| 8 | **Rank (final)** | 16.1 | 0 | 0.74 | 0.983 | 0.26 | 0.99 | 0 | 0.58 / 0.96 |
| 12 | gap6 | 6.0 | 0 | 0.48 | 0.832 | 6.83 | 0.96 | 6.7 | 0.04 / 0.98 |
| 12 | classic | 61.9 | 3.06 | 0.80 | 0.995 | 0.21 | 0.99 | 0 | 0.69 / 0.98 |
| 12 | merge sort | 28.8 | 0 | 0.69 | 0.960 | 1.38 | 0.97 | 0 | 0.61 / 0.95 |
| 12 | **Rank** | 32.1 | 0 | 0.77 | 0.989 | 0.45 | 0.97 | 0 | 0.65 / 0.97 |
| 20 | gap6 | 6.0 | 0 | 0.50 | 0.855 | 16.8 | 0.99 | 14.7 | 0.01 / 0.96 |
| 20 | classic | 114 | 5.88 | 0.81 | 0.997 | 0.26 | 0.96 | 0 | 0.75 / 0.98 |
| 20 | merge sort | 60.9 | 0 | 0.68 | 0.958 | 4.69 | 0.99 | 0 | 0.66 / 0.95 |
| 20 | **Rank** | 76.5 | 0 | 0.78 | 0.997 | 0.35 | 1.00 | 0 | 0.74 / 0.96 |
| 30 | merge sort | 107 | 0 | 0.66 | 0.956 | 11.2 | 0.98 | 0 | 0.68 / 0.94 |
| 30 | **Rank** | 144 | 0 | 0.79 | 0.998 | 0.45 | 1.00 | 0 | 0.77 / 0.96 |
| 60 | gap6 | 6.0 | 0 | 0.59 | 0.905 | 100 | 0.97 | 54.8 | 0.00 |
| 60 | merge sort | 269 | 0 | 0.67 | 0.951 | 42.2 | 1.00 | 0 | 0.72 / 0.95 |
| 60 | Rank, cap n log2 n - n | 295 | 0 | 0.78 | 0.997 | 3.03 | 1.00 | 0 | 0.78 / 0.95 |
| 60 | **Rank** | 355 | 0 | 0.79 | 0.999 | 1.37 | 0.97 | 0 | 0.80 / 0.96 |

How to read it:
- **tau stays near 0.8 for every good method**, because about a third of all pairs are closer than the owner can see. vis_err
  is the column that separates the methods.
- **Equal budget against the sort** ("rank-eq", cap n log2 n - n): vis_err 0.44 against 1.38 at n = 12, 1.26 against 11.2 at
  30, 3.0 against 42 at 60.
- **Classic** reaches the same accuracy as Rank with about twice the answers, and re-asks 1.5 to 8 pairs per burst.

**Sensitivity**, n = 8 / 20, Rank against the sort:

| case | Rank vis_err | sort vis_err |
|---|---|---|
| strength spread x0.5 | 0.27 / 0.47 | 0.38 / 4.52 |
| strength spread x2 | 0.15 / 0.45 | 0.29 / 2.62 |
| owner lapse 5 % | 0.54 / 1.30 | 0.69 / 5.87 |

**Variants** (`sim-main.log`, n = 12 / 20):

| variant | answers | vis_err | verdict |
|---|---|---|---|
| no coverage path | 30.7 / 73.7 | 0.41 / 0.57 | same cost |
| fit lapse 3 % | 31.4 / 75.0 | 0.52 / 0.47 | no gain at eps 0 |
| 5 % repeats | 32.4 / 75.9, re-asks 1.2 / 2.7 | 0.46 / 0.64 | no gain |
| fit with the runtime NU 1.0 | 27.3 / 63.2 | 0.69 / 0.94 | stops early: use 0.6 |

**Stop variants** (`sim-var.log`): EVM < 1 or 2 saves 15 to 30 % of the answers for 2 to 3 times the visible errors;
"either" stops too early on 3 to 5 frames.

**Kill criterion for the method (owner, after 10 bursts in Rank mode):**
- Kill or revise if any of these holds:
  - the owner's review marks frames out of place in more than 25 % of finished bursts (C had 7 of 41 = 17 % with 6 answers);
  - the measured cycle share exceeds 8 %;
  - the answers per burst exceed the p90 of the table by more than 30 % on the median burst size.
- The first two point to a model problem (nu, a lapse), the third to the stop rule.

## 8. Spec for sparrow (via magpie)

**`field/pairs.py`** (bump `VERSION` to `pr8-png`: the pairing changes, the crops do not):
- **Constants:**
  - `RANK_MODE = 'rank'` (mode column, and the value of `"gap": {"mode": "rank"}` in a set file);
  - `RANK_NU = 0.6`, `P_IMPLY = 0.95`, `P_RESOLVED = 0.9`, `EIG_MIN = 0.02`, `RANK_CAP_A = 1.0` (cap = max(n, ceil(RANK_CAP_A n
    log2 n)));
  - `RANK_GH = 24` (Gauss-Hermite nodes);
  - roles in the note column: `cover`, `eig`, `review`; listed pairs keep `rejudge`. (As built: the mode column of every Rank row
    is `rank`, except a listed pair, whose row says `rejudge` in both columns. `analysis-scripts/pairval/fullorder.py`
    (`comps_of_rows`) counts the `rejudge` rows as the item's listed answers next to `cover`, `eig` and `review`.)
  - (As built, sparrow 2026-10-21, on the coordinator's request:) a path pair is not asked when the fit puts it one way with
    `P_IMPLY` or more AND both of its frames are already in an answered pair, so every frame still sits in at least one asked
    pair. With no listed pairs the rule never fires (each path pair brings a new frame).
- **New module functions** (port from `proto/2026-10-21-pr-lib.py`, numpy only):
  - `davidson(d, nu)`, `pair_moments(t, cov)`, `p_order(t, cov)`, `eig_pairs(t, cov, nu)`.
  - Optionally `fit_bt_vec(n, comps, nu)`, a vectorised `fit_bt` (equal to 1e-12; test below). `fit_bt` itself is unchanged.
- **New `Burst` methods:**
  - `rank_cover()`: the seeded shuffle path over the usable frames (seed crc32(key + ':rank')); stable across reopen.
  - `rank_fit()`: `fit_bt(nf, frame comps, nu=RANK_NU)` on `live_comps()` frame-frame rows; cached by the number of live
    comps.
  - `rank_next(held)`:
    1. the first listed `ask` pair with no judgement (when the set lists pairs);
    2. else the first path pair with no judgement;
    3. else the max-EIG pair with `pair_n == 0`, not in `held`, max(P) < `P_IMPLY`;
    4. ties broken by (i, j).
    - Returns (i, j, role) or None.
  - `rank_settled()`: the adjacent rule.
  - `rank_done()`: path and listed pairs done, and (settled, or no pair with EIG >= `EIG_MIN`, or at the cap).
  - `rank_order()`: frames by posterior mean, with the adjacent P. `review_order(by='you')` uses it in Rank mode.
  - `rank_view()`: dict(seen, n, answers, cap, done) for the progress line.
- **`Manager`:**
  - `gap_config` accepts mode `rank`;
  - `_fill_gap` (or a new `_fill_rank`) queues at most one EIG pair ahead (any number of path or listed pairs);
  - after each pick, drop queued EIG pairs now implied, or all of them when `rank_done()`;
  - `_replay` keeps `rank` and `rejudge` rows of the burst in force;
  - `status()` adds `rank_view()`;
  - `review_pairs` in Rank mode: up to 2 EIG pairs per flagged frame, restricted to pairs that involve it;
  - `rerate()` refuses when the set has a `prereg` block;
  - `review()` offers only `by=you` for such a set.
- Rank mode needs no scores (like `ask`): `gap_ready()` is true at once. Score columns stay blank in the rows.

**`viewer/pairs.html`:**
- Progress text in `showProg` for Rank mode: "Frames seen k of n, then answers a of at most c" (path phase, then EIG phase).
- The done screen: "Burst done", then the review grid with the owner's order, tied groups marked "about equal".
- No order or score during rating.
- Hide the rerate button when the status says `prereg`.
- Hover tips name the keys, as now.

**Set files:** `"gap": {"mode": "rank"}` per set (or per item), optional `"cap_a"`. The low-ISO t2 file gets it per Amendment 1,
in a new file name (the old one stays byte-identical).

**`analysis-scripts/pairval/`:** a `fullorder` estimator (A2 secondary) next to the HT one in `build_lowiso_set.py` or
`validate.py`. Run only after the owner finishes.

**Tests:**
1. `fit_bt_vec` against `fit_bt`: max abs difference < 1e-12 on 20 random burst graphs with ties.
2. `eig_pairs` at m 0.5, s 1.2, nu 1, no lapse: equal to a 400k-draw Monte Carlo within 2e-3.
3. A scripted owner (the proto's `Owner`) on n = 3, 8, 20, three seeds:
   - no pair asked twice;
   - every frame in a pair after n - 1 answers;
   - stop at or below the cap;
   - mean answers within 15 % of section 5.
4. Determinism: the same key gives the same path and the same next pair after a reopen (`_replay`) and after undo-redo.
5. A listed item: the listed pairs come first, in order. Listed pairs already answered (`rejudge` rows in a scratch picks
   file) are not asked again. `rerate` is refused. The review offers only `by=you`.
6. Headless viewer check on a sparrow port (8101-8109) with a scratch state and a scratch set file of 2 bursts; woodpecker
   for the page flow.

## 9. Checked, derived, guessed

- **Checked numerically:**
  - the owner consistency numbers and the owner model's posterior-predictive check;
  - EIG quadrature against Monte Carlo;
  - the vectorised fit against `fit_bt`;
  - all simulation tables;
  - the low-ISO CI simulation on the real design.
- **Derived:** the three-outcome EIG, I(y; t) = I(y; d) since y depends on t only through d; the ignorability of the
  listed-first design for the fit; the standard-trial share 2 log2 n / (n - 1).
- **Cited:**
  - Hybrid-MST (GM below one standard trial, MST after);
  - ASAP (full EP update, ASAP-approx online, MST batches; sorting is not clearly worse on SROCC in their simulations);
  - Mohammadi and Ascenso 2023;
  - EZ-Sort 2025;
  - Smith 2016 (abstract only).
- **Assumed:**
  - the templates represent the owner's bursts;
  - the jitter for n above a template's size;
  - the machine-score noise of the two current baselines;
  - the classic stop approximated by an unchanged rank order;
  - the low-ISO truth model (the mean of the arms plus noise; J agreement calibrated to 0.81).
- **Not established:**
  - how a real owner reacts to more answers per burst (fatigue raises the lapse; the 5 % lapse rows bound it);
  - whether nu differs between dark and bright crops (R against H: 13 % against 4 % ties).

## 10. Files

- `notes/eagle/proto/2026-10-21-pr-lib.py`: the model, the fit, EIG, the visible-error measure and `RankSampler`; it carries
  a self-test.
- `notes/eagle/proto/2026-10-21-pr-consistency.py`: the owner consistency analysis, the nu / eps fit, the posterior-predictive
  check and the templates.
- `notes/eagle/proto/2026-10-21-pr-sim.py`: the sampler simulation (`PR_SIM=variants`, `PR_SIM=final`).
- `notes/eagle/proto/2026-10-21-pr-lowiso-ci.py`: HT against the full-order estimator on the t2 design.
- Scratch (not in git): `<magpie-data>/_scratch/eagle-pairrank/` holds the picks copies, `cons/consistency.json`,
  `cons/templates.json`, `sim-*.json` / `.log` and `lowiso-ci.*`.
