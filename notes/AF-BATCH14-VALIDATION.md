# Batch 14 validation: dart-only A/D −2 vs +2 stall test

Review of `AF-BATCH14-ANALYSIS.md`, 2026-09-24. I re-derived every number used here from
`cr3/batch14/bird_frames.csv` with my own pandas code in
`<scratch>/val14/`
(called `val14/` below). I used the analyst's `opus14/` pickles only to diff results. I did not run `af_bird.py`
and did not edit any repo script or findings file.

My implementation is independent of the analyst's:
- Loader, takeoff merge, session detection and block/path numbering are written from scratch (`core.py`, `stall.py`).
  Sessions come from the time gap plus the rep reset, not from the analyst's rep-sequence rule.
- The stall rule is written from the V13 text: ≥5 consecutive flight stills (t_ms ≥ 0, `bird_in`, non-advancing
  t_ms dropped, camera order), `af_overlap` ≥ 0.25, not frozen, strip `ok`, e = sign(v)·(z_focus − z_head) ≤ −40 mm,
  |v| > 50 mm/s, with v from a ±2-still central difference on the interpolated head depth.
- Statistics use my own exact Fisher/McNemar code (`st.py`; scipy is not installed), my own exhaustive block
  permutation, a beta-binomial likelihood, and an exact stratified conditional test.

## 1. Verdict table

| Claim | Ruling | Evidence (script in `val14/`) |
|---|---|---|
| Stall rule applied blind, V13 rule unchanged | **CONFIRMED, with 2 caveats** | Labels match the analyst takeoff by takeoff (0 mismatches for P, S_floor and run length). The file times show `prereg14.txt` 02:56:56 before `stall14.py` 02:57:32. Caveats: (a) the prereg lists about 8 tests but names no single decision test and no α; (b) the primary "P" is *not* the batch-13-equivalent rule (section 3). |
| n = 44 / 45; merge 45+47; tk11 excluded | **CONFIRMED** | `stall.py`, `qc.py`. The merge is right: t_ms runs 1276 → 1396 across R52_3918 (fmt 4) + 2 no-code stills. tk11 keeps only 7 flight stills after the drop. On a camera-clock time axis its longest behind-run is 4, so it is not a V13 stall either way. Including it cannot change the counts. |
| Sessions, block sequence, 4/18 prompt deviations, pathRep pairing | **CONFIRMED** | Same sessions, blocks and pathReps (0 mismatches). Own path check on depth trajectories: RMS difference 5.7 mm within a pathRep vs 60.6 mm between; nearest neighbour has the same path in 67/75 flights (`paths.py`). |
| Stall rate 14/44 vs 7/45, RD −16 [−33, +1.5], Fisher 0.085, block perm 0.197 | **CONFIRMED (numbers)** | `stats1.py`, `stats2.py P`: identical. Block permutation p = 0.197 (48,620 assignments). |
| Matched pairs 13/34 vs 3/34, McNemar 0.013; cluster sign-flip 0.094 | **CONFIRMED (numbers), WEAKENED as evidence** | Fisher on the *same* 68 flights, unpaired, gives p = 0.009. So the small p comes from the subset, not from pairing. Path does not predict a stall (path-clustering permutation p = 0.76). The treatment varies only between 14 blocks, and blocks are over-dispersed. The honest paired p is the 7-cluster value, 0.094. |
| Fragile: block 0 holds 4 of 14; without it p = 0.29 | **CONFIRMED, and worse than stated** | −2 stalls sit in 3 of 9 −2 blocks: blocks 0, 13 and 14 give 10/15. The other six −2 blocks give 4/29 = 14 %, the same as +2 (7/45 = 16 %). Drop block pair (0,0) and McNemar becomes p = 0.109. |
| Edge-floor variant 14 vs 9, p = 0.23 | **CORRECTED → 14 vs 8, p = 0.146** | One of the two extra +2 floor stalls (tk92, R52_3589–3598) is an artefact: the run bridges two dropped stills. R52_3594 has error −30 mm; R52_3595 has overlap 0.23. When a dropped still breaks the run (either time axis), S_floor = 14/44 vs 8/45, Fisher 0.146, block perm 0.275, matched 13 vs 4, McNemar 0.035, cluster 0.125 (`gaps.py`). P is unaffected. |
| Edge handling decides the result | **PARTLY** | It never flips the direction. It moves the pre-registered primary between p = 0.085 (P) and 0.146 (S_floor, gap-fixed), and the cluster p between 0.094 and 0.125. The rule that *generated* the hypothesis in batch 13 is S_floor, not P (section 3). |
| Box tracking identical between settings | **CONFIRMED as "no detectable difference"** | Box-on share −0.00 [−0.07, +0.06]. Freeze share −0.01 [−0.19, +0.19]. The freeze CI is ±19 points, so "identical" is too strong. |
| Stall size, given a stall, identical | **CONFIRMED as "not distinguishable"** | Length 7 vs 6 stills, mean error −60 vs −65 mm, worst −78 vs −79, onset 1184 vs 1136 ms; permutation p 0.52–0.89 with 14 vs 7 stalls. The run-length tail differs, though: runs ≥ 8 stills are 6 vs 1 takeoffs. |
| First-loss difference is an artefact | **CONFIRMED** | First loss (≥ 1 still): −583 ms [−1262, +90]. With ≥ 2 consecutive stills off: −127 [−737, +478]. |
| Paired lag gains for +2 all come from the stall effect | **WEAKENED → "mostly"** | In stall-free pairs, along travel at 200–400 mm/s is still +2.9 mm (p = 0.14), about 60 % of the full +5.1. The 90th percentile does drop to −1.0 (p = 0.64). Selecting on "no stall" conditions on the outcome, and a stall is itself the lag tail. The data cannot separate "fewer stalls" from "slightly less lag". |
| MDE; "about 60 matched pairs" needed | **REFUTED (the 60 pairs)** | Outcomes are uncorrelated within a path pair, so pairing buys no power. Simulated McNemar at 32 vs 16 %: 60 pairs → 44 % power, 120 pairs → 79 % (`power.py`). The analyst's unpaired figure (~110 per arm) is right. |

**Overall:** batch 14 does not confirm the A/D −2 stall lead. The prereg names no single decision test, and every
pre-registered test that respects how the setting was assigned (5-flight blocks) misses α = 0.05. The small p-values come from
analyses that are post-hoc (7-pair McNemar, session MH) or that treat takeoffs as independent, and those blocks are demonstrably over-dispersed.
The pre-registered path-pair-stratified test is one of these: done as an exact conditional test it gives p = 0.004, but the analyst ran it with an
unstratified statistic (p = 0.080), and either way it assumes no block effect. The direction is consistent (−2 worse in every ≥ 4-still variant; equal at ≥ 3 stills,
posterior P(−2 worse) ≈ 0.90 with block clustering). The effect sits in 3 of 9 −2 blocks, and a
first-block/warm-up explanation for block 0 cannot be excluded. **Status: lead, unchanged in kind, a bit stronger
in direction.**

## 2. Blindness and the n

- **Timing:** the per-file mtimes in `opus14/` are consistent with the claim: inventory → path check → prereg → stall labels
  (36 s later) → primary. Before the prereg, the analyst had seen `bird_summary.txt`. It shows per-setting in-focus shares by time
  bin (e.g. 200–300 ms: 53 % vs 46 %). That is only weakly related to ≥ 1 s stalls and is not a real unblinding.
- **Parameters:** the rule parameters are exactly V13's (40 mm, 5 stills, ±2 difference, 50 mm/s, `ok` only). I re-implemented it and
  got the same 21 stall takeoffs and the same longest-run length for all 89 flights (`stall.py`, diff against `stall_batch14.pkl`).
- **No decision rule:** the prereg names Fisher, Newcombe, the bootstrap, the block permutation, the session-stratified permutation,
  MH/stratified by path pair and by pathRep, and the pathRep sign-flip, all without a primary test or α. Taken
  literally, the pre-registered path-pair-stratified test at takeoff level gives an exact conditional p = 0.004
  (`cmh.py`). That makes the prereg's own menu span p = 0.004–0.197 on the same labels. A confirmatory run needs one test.
- **n:** 91 takeoff ids; 45+47 merged; tk11 QC-excluded. The merged takeoff (A/D −2) has a longest behind-run of 1, so it is no stall under any variant.
  tk11 (first flight of session 2, A/D −2) does show a sustained 40–87 mm lag on camera time, but with the box off (overlap < 0.25) in 6 of
  its last 10 stills. It is not a V13 stall.

## 3. Which rule is "the V13 rule"?

- **Batch 13 had a bug:** its CSV was decoded with the `focus_on_ruler` bug. Near-end clipped stills (u ≥ 0.94) are `ok` there, and the V13 rule
  counted them. Batch 14 was decoded after the fix, so those stills are now `edge`, and P drops them.
- **Batch 13 under each handling** (`b13.py`):
  - V13 as run: −2 4/26, +2 0/18 (darts 3/5 vs 0/4).
  - P-equivalent (clipped stills break the run): **−2 2/26, +2 0/18 (darts 1/5 vs 0/4)**. R52_4501 and R52_5726 disappear.
  - S_floor (clipped only when the clip direction makes the error a floor): 4/26 vs 0/18, identical to V13 as run.
- **So:** the batch-14 primary P is a stricter rule than the one that produced the hypothesis. Under P, batch 13
  itself would have been 2/26 vs 0/18. The consistent comparison is S_floor on both batches. On batch 14, after
  fixing the gap bridge, that gives 14/44 vs 8/45 (RD −14 points, Fisher 0.146). The analyst said S_floor is the
  batch-13-equivalent rule, but kept P in the headline.
- **Run-length threshold** (`stats1.py`, P rule): the effect lives only in long runs.

  | ≥ stills | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
  |---|---|---|---|---|---|---|---|
  | −2 / 44 | 24 | 20 | 15 | 14 | 11 | 8 | 6 |
  | +2 / 45 | 27 | 20 | 10 | 7 | 4 | 2 | 1 |
  | Fisher p | 0.67 | 1.00 | 0.25 | 0.085 | 0.051 | 0.050 | 0.058 |

  Short behind-excursions are equally common. If there is an effect, it is in how long the lens stays behind.

## 4. Which p-value is honest

| Analysis | Unit | p (P rule) | p (S_floor, gap-fixed) | Valid if |
|---|---|---|---|---|
| Fisher, all flights | takeoff | 0.085 | 0.146 | no block effect |
| Exact stratified, stratum = block pair | takeoff | 0.004 | 0.010 | no block effect |
| McNemar, 34 matched pairs | pair | 0.013 | 0.035 | no block effect |
| Beta-binomial LRT, 18 blocks | block (modelled) | 0.15 | 0.21 | beta-binomial block effect |
| Sign-flip over 7 block pairs | block pair | 0.094 | 0.125 | always (exact); min p 0.016 |
| Block-label permutation, 18 blocks | block | 0.197 | 0.275 | always (exact) |

- **The takeoff-level tests assume no block effect:** within a block pair, A/D varies only between the two blocks, so any block-level shift is fully
  confounded with the setting. The takeoff-level tests are valid only if blocks are not over-dispersed.
- **The blocks are over-dispersed:**
  - Block-count dispersion, permuting outcomes within arm: p = 0.034; within arm × session: p = 0.10 (`disp.py`).
  - Beta-binomial ρ̂ = 0.14.
  - Session 1 vs session 2 at +2: 6/20 vs 1/25 (p = 0.034). So stall propensity demonstrably drifts over time.
- **Honest summary:** p ≈ 0.09–0.2 for P, ≈ 0.13–0.3 for S_floor. The Bayesian beta-binomial with flat priors gives P(p₋₂ > p₊₂) = 0.90,
  RD 15 points [−7, +37] for P, and 0.87, RD 13 points [−9, +36] for gap-fixed S_floor (`bb.py P`, `bb.py floorgap`).
- **The 0.013 is not the right number:** it is post-hoc (not in the prereg), and its advantage over Fisher comes from dropping the two
  unmatched block pairs (S1 blocks 4–5 at +2 held 4/10 stalls), not from pairing. Fisher on the matched
  subset alone gives 0.009.

## 5. First-block / warm-up

- **Block 0:** the first block of the day (−2) went 4/5, with the longest, deepest stall of the batch (R52_8297: 12 stills, −145 mm).
  Block 1 (+2) flew the *same five paths* 1 minute later and went 0/5.
- **Nothing in the data marks block 0 as different** (`warm.py`):
  - Pre-takeoff |error| 5.1 vs 6.3 mm.
  - Box on the bird at t = 0 in both.
  - Burst start, peak depth speed (565 vs 533 mm/s), distance and turn are all normal.
  - So there is no sign of late acquisition or of the user starting badly.
- **Earlier batches show no warm-up:** the first 5 flights of batches 10–13 stalled 1/20 (the V13 rule, own code, `other.py`). That is below the
  overall rate, so there is no generic warm-up. Those first blocks were mostly not darts, though (4 darts, 1 stall).
- **Session 2's first block:** also −2, it went 1/4 (+ tk11 lag-like but not a stall).
- **Ruling: UNTESTABLE here.** Block 0 cannot be separated from "first block of the day" because −2 opened both
  sessions. Without block 0: P 10/39 vs 7/45 (p = 0.29); S_floor gap-fixed 10/39 vs 8/45 (p = 0.43).
- **The clustering is not only block 0:** blocks 13–14 (two consecutive −2 blocks, 16.5–18.6 min) went 6/10, and the +2 blocks either side
  went 1/5 and 0/5. That pattern fits a real but intermittent −2 effect as well as a time-local state plus chance.
  Only a design that alternates the setting faster than that state changes can tell these apart.

## 6. Can batch 13 and batch 14 be combined?

- **Pre-specified meta-analysis:** none exists. Neither `AF-BATCH13-VALIDATION.md` nor `AF-TESTS.md` defines a
  pooled test, and batch 14 was run as a standalone confirmation.
- **Pooling for a test is not legitimate:**
  - Batch 13 is the data that selected the hypothesis.
  - Batch 14 was then tested at α = 0.05 and missed.
  - Pooling afterwards is a second look at the same α, so type-I error is inflated. Pooled numbers are shown only to show why they tempt:
    batch-stratified exact one-sided p = 0.015 (b13 all flights + b14 P), 0.031 with b13 under the P-equivalent rule
    (`combine.py`). All of them ignore block clustering.
- **A Bayesian update is fine for estimation, not for confirmation:**
  - With batch 13 darts at full weight: RD 18 points [2, 34].
  - With all batch-13 flights at half weight: 15 points [0, 29].
  - Both ignore clustering and batch-13 selection (winner's curse), so treat them as upper-ish estimates.
- **Use them for:** sizing the next run with a shrunk effect of about 10–15 points, not the observed 16–29.
- **If a combined test is wanted anyway:** fix it *now*, before new data. Use an inverse-normal combination with fixed weights
  (e.g. √(n₁₄/(n₁₄+n₁₅))), one z per batch from the block-level statistic, and a stricter final threshold (e.g. two-sided
  0.025) to pay for the batch-14 look. The cleaner option is to let batch 15 decide on its own.

## 7. Most informative next test

**Dart-only, A/D −2 vs +2, the setting alternated every flight, one pre-registered test.**

- **Switching:** register A/D −2 and A/D +2 in two custom shooting modes (C1/C2, identical otherwise) and flip the mode dial
  between flights (~1 s of the ~10 s gap). The EXIF read-back already verifies every setting per file.
  - With strict ABAB… alternation, flight i of block 2j and flight i of block 2j+1 automatically get different settings.
    Every path is flown once at each setting, ~65 s apart, and no block is single-setting. That removes the
    block/time confound that decides the batch-14 result.
- **Size:** at 32 vs 16 %, 120 pairs (240 flights) give 79 % power (McNemar, simulated). For a shrunk 28 vs 16 %, it needs about 170 pairs.
  - Plan 120 pairs as the minimum, 170 for a 12-point effect.
  - If blocks of 5 are kept, it needs about 33 block pairs (≈ 165 per arm) at ρ = 0.14 for 80 % power at 32/16.
- **Time:** about 12.5 s per flight, so 240 flights take about 50 min of shooting plus switching.
  - Split it into two sessions of about 120 flights on different days, and use session as the stratum.
  - Start one session with +2 and the other with −2. Pre-declare that the first 2 flights of each session, one per setting, are discarded.
- **Storage:** batch 14 used 133 GB for 5,653 files (~24 MB each). 120 flights ≈ 7,400 files ≈ 180 GB, and the SSD has 189 GB free.
  So decode and offload between sessions, or free space first.
- **Pre-register:**
  - **Primary:** S_floor with gap-honest runs (the batch-13-equivalent rule; a dropped still breaks a run). The test is an exact McNemar on
    same-path pairs, two-sided α = 0.05, at fixed N with no interim look.
  - **Secondary:** P, run length ≥ 7, a session-cluster sensitivity, and along-travel error at 200–400 mm/s.
  - **Fixed in advance:** the merge/exclusion rules (non-advancing t_ms, corrupt takeoffs).
- **Stays within the constraints:** electronic shutter, same lens, monitor, page `?test=dart`, TS 0, Case Manual. The only added action is the mode-dial flip.

## 8. Reproduce

```
cd <scratch>/val14
python3 stall.py        # own labels + sessions/blocks/paths -> tk14.pkl
python3 stats1.py       # counts, edge variants, run-length threshold curve
python3 stats2.py P     # block table, block perm, ICC, matched pairs, McNemar, 7-cluster sign flip, leave-one-cluster-out
python3 stats2.py floor
python3 gaps.py         # dropped-still bridging: tk92 artefact, gap-honest S_floor
python3 cmh.py          # exact stratified test by block pair
python3 disp.py         # block over-dispersion permutation
python3 bb.py P; python3 bb.py floorgap   # beta-binomial LRT + Bayesian RD (floorgap column added to tk14.pkl from gaps.pkl)
python3 cov.py; python3 warm.py        # position/session/time, covariates, block-0 checks
python3 other.py; python3 b13.py       # batches 10-13 warm-up; batch-13 under P / S_floor
python3 qc.py; python3 paths.py        # tk11, merge, path verification
python3 sec.py          # box, first loss, lag metrics, stall-free pairs, stall size
python3 combine.py; python3 power.py   # pooling illustrations, power simulations
```
