# NN sharpness scorer, round 3: handoff for a new training strategy (for Gemini)

Written 2026-10-15 by the Magpie lead. Read this together with `notes/2026-10-15-nn-problem-statement.md` (the task, the data,
the labels, the physics, the evaluation protocol) and `notes/2026-10-15-nn-model-handoff.md` (your `run_pairs` hand-off). This
note does not repeat them. It says what changed, what we measured on `run_pairs`, what the new budget is, and which training
strategies to try. Paths use `<magpie>` (the repository) and `<magpie-data>` (the data folder). Marks: **measured**, **human**
(the owner's own judgement), **agent** (a label made by a Claude agent), **guess**.

## 1. What changed since your last hand-off

### 1.1 The relaxed budget (the owner's decision, 2026-10-15)

The network may now be much larger, because a good network could replace several hand-built measurements (Fusion Score,
Green Detail, Band Ladder, the noise gate).

- Target: at most about **100 ms for a 480 px crop** (plane window 272 x 272) on **8 CPU threads** with onnxruntime. A network
  of a few million parameters and up to roughly 10 GFLOP per crop fits.
- **GPU acceleration is welcome**, through the same ONNX file (onnxruntime CUDA, DirectML or CoreML providers). Rules:
  the model must use plain ONNX operators only (opset 17 or lower, no custom ops); no GPU vendor may be required; the CPU path
  must still work and must give the same ranking as the GPU path (report the maximum rank flip on the 690 frames).
  CPU fallback budget if a model is only fast on GPU: at most 500 ms per crop on 8 threads.
- A bigger **teacher** that is distilled into a runtime model is still allowed, but is no longer necessary for size reasons.
- Report the real time on CPU (1 and 8 threads) and, when you have a GPU, on GPU, for a 480 px crop, with batch size 1.

### 1.2 What we measured on `run_pairs` (human picks, series-bootstrap 95 % CI)

We re-scored your `run_pairs` model independently (sparrow, 2026-10-15; nothing else was changed). Findings:

- Your headline 0.8881 is on all 1108 decided pairs of 20 series, and 76 % of them are **training rows** (train accuracy at
  the chosen epoch 0.9038). Band Ladder's 0.924 was measured on **773 other pairs** (series 0-11 only), so the two numbers do not
  compare. The epoch (119) was chosen by the maximum of validation accuracy on the held-out series 8-11, so the held-out figure
  is optimistic by about 0.01-0.02.
- **Held-out series 8-11 (256 pairs, the only clean test):** run_pairs 0.836 [0.818, 0.863]; Band Ladder 0.895 [0.857, 0.935];
  Green Detail 0.785; run 2 0.695. net minus Band Ladder -0.059 [-0.114, +0.004]; net minus Green Detail +0.051 [+0.030, +0.067].
- **Top-round pairs on series 8-11 (49 pairs):** net 0.898, Band Ladder 0.796, difference +0.102 [0.000, +0.265]. This is the
  only place the net leads.
- `mg_p` exists for only 96 of the 256 held-out pairs. On those, net 0.896, `mg_p` 0.646.
- **Normal ISO collapses.** Leave-one-burst-out on the owner's field sets (human): G (854 graded frames) AUC 0.761 against
  merged11 0.929 (-0.168 [-0.287, -0.076]); N (near-miss bursts) pair accuracy 0.726 against 0.846; P (pair picks, registered
  crop) 0.731 against 0.780. So the model learned a high-ISO scorer and not a general one.
- Combining net with Band Ladder in a leave-one-series-out logistic fit adds +0.004 to +0.012, CIs span 0. At the linear level
  the network has no information that Band Ladder lacks.
- Timing: 3.8 ms (8 threads), 20 ms median (1 thread).

Reading (**guess**): with 20 training series and 1108 pairs, fine-tuning a 85 k parameter model on picks is limited by data and
by the epoch selection, not by model capacity. The new strategies below attack data volume, label noise, the normal-ISO
regression and the subject-selection problem (a tilted subject has different sharp parts in different frames).

### 1.3 Test discipline (the old test is burnt)

Series 8-11 chose your epoch, so they are no longer a clean test for that model family. For new work:

- Use **nested leave-series-out**: an outer loop of 5 folds by series for the final numbers, an inner loop (or a fixed epoch
  count chosen on the inner folds) for every choice. Never pick an epoch, a learning rate or an architecture on the outer test series.
- Report one **held-out-only** headline: rows from series the model never trained on, on pairs that the baselines also have
  (series 0-11, 773 pairs), the baselines on the **same rows**.
- The owner shoots more extreme-ISO stacks. When they arrive they are the **locked test**: nobody tunes on them. Keep a code path
  that scores a folder of new series with a frozen model.
- Report accuracy by the owner's rating gap (below 1, 1 to 3, above 3), top-round pairs, and hit1 / hit3, as in the problem statement.
- Label the sources in every table (human or agent). Shuffled frame order must give 0.50 on the same pair list.

## 2. Data inventory (what exists, what to build)

- **High-ISO picks (human):** `<magpie-data>/_scratch/nn-train-export/` (README, `loader.py`): 1669 judged pairs, 23 series (20 with
  picks), crops and RAW green planes (30 frames x 271 x 271 per series), noise lines, registration shifts. Your main set.
- **Normal-ISO field pairs, P (human):** 46 bursts, 2810 picks (`<magpie-data>/pair-sets/rate-2026-10.json`). The crops are not
  in the export. We (not you) will rebuild an export in the same format on request: ask, and say how many bursts you want held out.
- **Graded set G and near-miss N (human grades):** `<magpie-data>/_scratch/nn-design/tables/{G,N}.csv`. Use only as test
  sets unless you agree a split with us; the machine columns of those tables are not labels.
- **Unlabelled RAW frames:** the 690 high-ISO frames (30-frame stacks), plus the raw archive. Good for self-supervision and distillation.
- **Agent labels:** focus-ladder physical labels, DPRAW disparity labels (`<magpie-data>/_scratch/nn-run2/`, 1.7 GB), Band Ladder
  and Green Detail readings. They are teachers and pre-training signals, never test labels.
- **Models so far:** `<magpie-data>/_models/nn/{run1,run2,run2s,run2-seed1,run_pairs}/` (backup copies).
- **Hand-built readings per frame** (series 0-11): `<magpie-data>/_scratch/hiiso-rank-test/feat-all/features.csv` and `feat-c/features.csv`.

## 3. Training strategies to test

Each strategy has a hypothesis, the recipe, a kill criterion and a cost. Run the cheap ones first. All are **guesses** until
measured. Keep every run seeded, resumable and logged, and keep one results table across runs in the section 5 format.

### S1. Cross-validated pair training with a wider model and a better pooling head (the baseline for everything else)

- Hypothesis: the epoch-selection optimism and the 4-series validation hide the real accuracy; a wider network (1-4 M
  parameters, receptive field of 256 sensor px or more) with a learned pooling head (attention or soft top-k over cells,
  instead of inverse-variance mean) fits "sharpest part of a tilted subject" better.
- Recipe: Bradley-Terry loss on `score_a - score_b`, ties as 0.5 weight, loss weight from vote count, conflicting pairs
  (15) at weight 0.5 or dropped (report both). 5 folds by series. Fixed number of epochs chosen on the inner folds. Ensemble the
  5 fold models for the final score (average the per-frame scores after z-scoring inside the burst).
- Kill: nested-CV held-out accuracy not above `run_pairs` 0.836 on series 8-11 and not above Band Ladder 0.895 on the same rows.
- Cost: low (you have the code). This is the reference every other strategy must beat.

### S2. Dense teacher distillation first, picks second (more data, fewer picks needed)

- Hypothesis: 1108 pairs cannot teach a model to read noise-limited detail, but unlabelled frames can, if a teacher is
  reliable. Band Ladder is the best reading at high ISO and Green Detail at normal ISO.
- Recipe: stage 1 pre-train on all unlabelled RAW windows (690 high-ISO frames at many crops and positions, plus the normal-ISO
  archive) with a **pairwise distillation loss** inside each burst (the net must order two frames like the teacher does, with
  the teacher's margin as a weight; not a regression onto the teacher's scale). Stage 2 fine-tune on the owner's picks with
  a low learning rate and a freeze of the early layers. Stage 3: report a **teacher-disagreement** table: where picks and
  teacher disagree, what does the student do?
- Kill: the stage 2 model is not better than S1 at equal size.
- Cost: medium. Risk: the student copies the teacher's errors; the disagreement table is the control.

### S3. Matched-noise synthetic ordered chains (the run 1 failure, repaired)

- Hypothesis: run 1 failed because it read noise as detail (anti-correlated at ISO >= 6400). Synthetic blur ordering is
  still a source of unlimited labels if the noise is matched to the target frame.
- Recipe: take the sharpest frames of the series (their noise is real), denoise by a **burst-registered median of the 3
  neighbouring sharp frames** or accept the noise, blur by the green-quincunx FFT blur (design note section 3, never per-plane),
  then **add Poisson-Gaussian noise with the target frame's (a, b) to reach exactly the target noise level**. Build
  chains of 4-6 blur levels (D from 0 to 24 px and beyond) and train with a listwise loss (Plackett-Luce) on the chain.
  Mix with picks at a fixed ratio (for example 1:1 per batch).
- Kill: no gain over S1 on the nested-CV test; or the net's scores on chains with the same blur but different noise differ more
  than the scores of neighbouring blur levels (a noise-sensitivity test, run it).
- Cost: medium.

### S4. Burst-relative (reference-conditioned) network

- Hypothesis: what the owner judges is relative: a crop beside another crop. A network that sees the pair (or the frame and the burst's
  reference) can use alignment and the same-noise cue directly, as the owner does.
- Recipe: input = registered crop A and registered crop B (4 channels, or a shared encoder with a cross-attention layer).
  Output = P(A sharper) with antisymmetry built in (`f(A,B) = -f(B,A)`), trained with the picks and with S3 chains. For a
  per-frame number at runtime: compare every frame with the burst's other frames and take the Bradley-Terry score of the
  tournament (cost: N x log N pair evaluations for N = 30; with a 100 ms budget per crop this needs the network to
  run on shared encoder features: encode every frame once, compare with a light head).
- Kill: a pair net that is not better than S1 on direct pairs, or whose tournament scores are not transitive (report the share
  of cyclic triples).
- Cost: high. The Burst Registration code exists in the repository (`field/regdetail.py`); the export has the registration shifts.

### S5. Residual on the hand-built readings (a model that cannot be worse than Band Ladder)

- Hypothesis: Band Ladder is strong and the net's information, if any, is small. A model that **starts from Band Ladder** and learns a correction
  tests whether the crop contains information that Band Ladder lacks.
- Recipe: score = `bl_rel` (z-scored in the burst) + `g(crop, bl_rel, gd_z, noise)`, with `g` initialised to 0 and an L2 penalty on `g`.
  The inputs of the hand-built readings come from the feature tables (for series 0-11) and from the runtime code
  (`<magpie>/field/bandladder.py`, `field/rawgate.py`) for new frames; ask us to export features for every frame you want.
- Kill: no held-out gain over Band Ladder alone, CI above 0 on the series-level bootstrap.
- Cost: low to medium. It is also the safest way to ship a network: if the correction is zero, nothing is lost.

### S6. Soft labels from a per-series Bradley-Terry fit (use the whole latent order, with uncertainty)

- Hypothesis: sparse picks are noisy, and training on each pair alone ignores that a series' picks form one consistent order.
- Recipe: fit a Bradley-Terry (with ties, Davidson) latent score per frame for each **training** series, with its posterior sd.
  Train on all pairs of frames (not only the judged ones) weighted by `P(order) = Phi(delta / sqrt(sd_a^2 + sd_b^2))`; low weight
  on pairs whose latent order is uncertain. Test on raw picks only. Do **not** regress the "peak frame" (the problem statement says why).
- Kill: no gain over S1, or the soft pairs raise train accuracy but not held-out accuracy.
- Cost: low (needs the BT fit only). Danger: circularity inside a series; the held-out series must come from the other folds.

### S7. Joint training with the normal-ISO human sets (repair the regression guard)

- Hypothesis: `run_pairs` lost at normal ISO because it never saw normal ISO picks. A single model has to rank everywhere.
- Recipe: add the P pairs (human) and the graded set G (as a ranking loss over frames of one burst: sharp > slight > soft >
  verysoft) in training, with a burst-level split: hold out 40 % of the bursts of each set, per ISO band. We rebuild the P export on request.
  Condition the model on (a, b) or `log ISO` and add a **per-ISO-band sampler** so high ISO is not drowned.
- Kill: normal-ISO held-out results are not within 0.02 of merged11 (G AUC, P pair accuracy) while high-ISO stays above S1.
- Cost: medium, plus our export work.

### S8. Rendered-crop input and RAW input compared (the label-mismatch test)

- Hypothesis: the owner judged the **rendered** 480 px RGB crop; a model that reads the same pixels may match his eye better,
  or may lose the noise information that makes RAW readings better. Nobody has measured this for a learned scorer.
- Recipe: one backbone that takes the rendered crop (`crops/sNN.npz`, 3 channels) and a second that takes the RAW planes
  (as before). Compare each alone and a late fusion, on the same folds. An ImageNet-pretrained small backbone is allowed for the
  rendered branch as an experiment only (it needs ONNX export and no extra download at runtime; say what you used).
- Kill: the rendered branch alone is below the RAW branch and fusion adds nothing.
- Cost: medium.

### S9. Hard-pair mining and the top-round curriculum

- Hypothesis: the deployment need is the order of the top frames. The run_pairs net led only there.
- Recipe: sample pairs by difficulty (small rating gap, near the stack peak, top-round) with an increasing share through training,
  with S1's loss. A second head predicts "this frame is among the top 5 of its stack" as an auxiliary loss.
- Kill: no gain in top-round accuracy and hit1 over S1 on the nested CV; or a loss on all pairs larger than 0.02.
- Cost: low.

### S10. Ensembles and a calibrated uncertainty output (what the runtime can use)

- Recipe: 5 fold models of the best strategy, report the spread of the ensemble per frame; a score is shown as "unsure" when the spread
  exceeds the gap to the neighbouring frame. Measure how often the ensemble spread predicts a wrong pair (a risk-coverage curve).
- Kill: the spread does not separate right pairs from wrong ones (AUC below 0.6).
- Cost: low, after S1.

### Suggested order

1. S1 (reference, nested CV), S9 and S6 on top of it (cheap).
2. S5 (cannot be worse than Band Ladder) in parallel.
3. S3 and S2 (more data), then S7 (normal-ISO repair; we rebuild the P export meanwhile).
4. S4 and S8 only if S1-S3 show that the information is there and the order of the top frames is the limit.
5. S10 on the winner.

## 4. Architecture notes for the larger budget

- Fully convolutional with a global pooling head; receptive field large enough to see a twig-width structure at 1:1 (at least 128
  plane px). Dilations or a U-Net style context path are fine.
- Inputs as before (G1, G2 shifted, noise-normalised, local-mean removed) plus optional channels: the **Bayer R and B planes**
  (the second source of detail; the existing readings use them for the noise gate), a log-ISO or (a, b) conditioning
  (FiLM), and optional Band Ladder band energies. Make each optional input a switch so ablations are one flag.
- No normalisation layer that depends on the batch (batch size 1 at runtime); use group or no normalisation.
- Output one scalar per frame plus an uncertainty. Keep the inverse-variance idea if the head stays a mean.
- Export checks: ONNX opset 17 or lower, dynamic H and W, identical output between PyTorch and onnxruntime CPU (maximum difference
  below 1e-3 of the score spread), and between CPU and GPU providers.

## 5. What to report back (one table per strategy, same format)

Same as the problem statement section 6, plus:

- Headline: nested-CV, held-out-only, series 0-11 (773 pairs), paired against Band Ladder and Green Detail on the same rows,
  series-bootstrap 95 % CI (2000 draws), and the pooled number. The `run_pairs` row (0.875 [0.852, 0.899] on those rows, of
  which the training rows make it optimistic) and the held-out 8-11 row (0.836) stay in the table for reference.
- Top-round accuracy, hit1, hit3, accuracy by rating gap.
- Normal-ISO guard (on the folds your model did not train on): G AUC against merged11 0.929, N pair accuracy against 0.846, P
  pair accuracy against 0.780 (registered crop). We score these ourselves with `<magpie>/analysis-scripts/nn/eval.py`
  if you hand over `model.onnx`; give the input recipe in the same format as the last hand-off.
- Time per crop: CPU 1 thread, CPU 8 threads, GPU, with the hardware named by type only.
- The list of unverified assumptions, as before.

## 6. Acceptance bars (decided by the lead, written down before the run)

A model **replaces** Band Ladder and the Fusion Score at high ISO only if, on the nested-CV held-out rows of series 0-11:

1. net minus Band Ladder is at least 0 on the pooled pairs, with the series-bootstrap CI lower bound above -0.03; and
2. net is not below Band Ladder on top-round pairs (point estimate), and hit1 is not below 0.75; and
3. the normal-ISO guard stays within 0.02 of merged11 (G AUC, N, P), or the model is wired for high ISO only; and
4. the CPU time is within section 1.1.

A model **complements** the hand-built scores if the leave-one-series-out combination (net + Band Ladder + Green Detail) beats
Band Ladder alone with the CI above 0. A result between the two stays a research result, with the number and its protocol.

## 7. Do not

- Do not use the picks of a held-out series for anything, including the choice of epoch, learning rate, ensemble weights, or a
  threshold.
- Do not quote training rows in a headline. Do not compare numbers computed on different pair lists.
- Do not train on G, N or the machine columns and then test on them.
- Do not treat the anchors as ordinary frames (problem statement section 5.4).
- No absolute local paths, serial numbers, owner names or GPS in any code or document you write; the repository is public.
- Do not read or write the owner's live ratings file.

## 8. Facts to keep straight

- Human labels: the owner's pair picks and grades. Everything else on the list in section 2 is an agent or machine label.
- The camera is a Canon EOS R5 Mark II; the scorer has to work on any camera, so read the noise line from each file, not from a table.
- The viewer runs the score on the AF box, on a subject mask, or on the tracked rectangle. The scorer takes **a crop**; where the crop
  came from (AF box, mask zone, tracked rectangle) does not matter to it, so train on rated squares and any crop of the subject.
