# Problem statement: a small neural network that ranks the sharpness of photos in a burst

Written 2026-10-15 for an external reader (Gemini) who has not seen the repository. Everything needed to understand the
task, the data, the labels, the evaluation and the constraints is here or in the files this note names. Paths are written
relative to two roots that the owner will hand over with the data: `<magpie>` (the git repository, public GPL-3.0-or-later
project "Magpie") and `<magpie-data>` (a data folder, not in git). The owner trains on his own larger PC; you design the
experiment and the code, he runs it, and results come back for scoring.

Status of this document: written from the project record. Three kinds of statement are marked: **measured** (a number from
a run with its protocol), **human** (the owner's own judgement) and **guess** (an idea that nobody has tested). Do not treat
a guess as a fact.

## 1. The product and why the network exists

Magpie rates the focus of Canon CR3 RAW photos. A photographer shoots bursts (20-30 frames in about a second) of a moving
subject (birds, cats, horses; the tool is subject-agnostic) with a 500-1000 mm lens and wants to know which frames are
sharp. Magpie already has hand-built scores: a calibrated probability `mg_p` (the "Fusion Score", a logistic model over
RAW edge and detail measures), a "Green Detail" reading (fine-detail energy in the green Bayer planes, noise-normalised)
and a high-noise ranker "Band Ladder". The network is a research candidate to replace or complement them, above all at
very high ISO (6400 to 51200) where the hand-built readings are weak.

What the network must do: **given a crop of a frame (the subject region), output one scalar sharpness score such that,
inside a burst, frames are ordered the way the owner orders them.** Only the within-burst order matters. The absolute
scale of the score does not.

## 2. Prior work: what was tried and what happened (read this before designing anything)

Design record: `<magpie>/notes/2026-10-14-nn-sharpness-design.md` (long, authoritative on the observation model, the
synthetic blur generator and the evaluation protocol). Results: `notes/2026-10-15-nn-run1-results.md` and
`notes/2026-10-14-nn-run2-results.md`. Training kit and scripts: `<magpie>/analysis-scripts/nn/` (`train.py`,
`prep_sources.py`, `prep_run2.py`, `eval.py`, `README.md`, `TRAINING-WINDOWS.md`).

### 2.1 Architecture A (used in runs 1 and 2)

- Fully convolutional, 84,523 parameters, seven 3x3 conv layers (three of them stride 2) plus two 1x1 layers.
- Input: two channels, the two green Bayer planes of the RAW (G1, and G2 shifted onto G1's positions), each as
  (plane minus 7x7 local mean) / sqrt(a m + b), i.e. in noise standard-deviation units. (a, b) is the frame's measured
  Poisson-Gaussian noise line; m is the local signal level. Tiles are 64x64 plane px (128 sensor px).
- Output per 8x8 plane-px cell: `mu` = log2 of the added blur disc diameter D (sensor px), `s` = log sd, `m` = motion logit.
  Frame score = inverse-variance mean of `mu` over the cells (lower D = sharper).
- Loss: Gaussian NLL of the label, plus BCE for motion, plus a within-source ranking term, plus (run 1) an auxiliary loss
  on machine blur readings (weight 0.3).
- Exported to ONNX and run with onnxruntime on CPU: about 12 ms for a 480 px crop on one thread (**measured**).

### 2.2 Training data used so far (all labels are physical or synthetic, never the owner's ratings)

- Run 1: synthetic blur (disc defocus 60 %, motion 20 %, both 20 %; D log-uniform 0.7-12 px) put with an explicit
  green-quincunx FFT blur on real sharp RAW windows; noise topped up to a target (a, b); contrast and exposure
  augmentation. Bundle: 242 sharp source crops plus 130 bursts with machine blur labels (the Registered Spectral Ratio
  reading of `<magpie>/field/pairs.py`).
- Run 2: adds real defocus tiles with **physical agent labels** (the lens focus distance of a controlled focus ladder, and
  Dual Pixel RAW A/B disparity), with a within-stack ranking loss. Package `<magpie-data>/_scratch/nn-run2/` (about 1.7 GB:
  `real_{train,val,test}.npz`, `split.json`, `manifest.json`), builder `analysis-scripts/nn/prep_run2.py`.
- Trained on the owner's laptop (RTX 4070, about 11 min per model). Resumable, seeded.

### 2.3 Results against the owner's own judgements (**measured**, burst-bootstrap 95 % CIs)

Test sets (all **human**, never trained on): P = Pair Rating picks of the owner (377 frames, 40 bursts, 1381 pairs);
G = the owner's grades of 854 frames in 47 bursts (AUC sharp vs soft); N = near-miss bursts (208 frames, 14 bursts).

- P pair accuracy: run 1 0.824, run 2 0.765 to 0.805 (three variants). Bar to clear: 0.854 (a plain Green Detail
  reading). The hand-built `merged11` reading scores 0.761 on the same protocol.
- G AUC: merged11 0.929; run 1 0.896 (-0.033, CI below 0); run 2 0.824-0.856 (worse).
- A linear control on the same synthetic data was as good as or better than the network on P (net minus linear -0.019 for
  run 1; -0.04 to -0.08 for run 2).
- Verdict: both runs killed as a general candidate. **Training on synthetic blur and on physical-distance labels did not
  reproduce what the owner's eye ranks.** The network adds nothing to merged11 + Green Detail pooled.
- A late, tiny positive hint: on 6 high-ISO stacks (110 non-tie pairs) run 2 scored 0.91-0.92 pair accuracy against 0.73
  for `mg_p`, but `mg_p` was missing on a third of the frames, so the comparison is unfair. A hint, not evidence.

### 2.4 Newest results on the high-ISO stacks (2026-10-15, the owner's picks, 12 series)

Pairwise accuracy on the owner's picks. All three scorers below are within noise of each other at finding the best frame.

- Best frame of a stack (hit1): Band Ladder 0.75 [0.50, 1.00], Green Detail 0.83, NN run 2 0.83 (12 series).
- Pairwise on 188 direct pairs among each stack's top frames: Band Ladder 0.915, Green Detail 0.899, NN run 2 0.883.
- Pairwise on all picks (earlier, 8 series): Band Ladder 0.924 [0.899, 0.946], Green Detail 0.711, NN run 2 0.620.
- Lesson: the network finds the best frame about as well as the hand-built scorers, but is weak at ordering the ordinary
  frames of a stack, which is where the owner's picks live.

### 2.5 Diagnosis of run 1 and run 2 on the high-ISO picks (2026-10-15, `notes/2026-10-15-model-improve.md`)

Human picks, series bootstrap 95 % CI, 12 series (773 decided pairs, 159 top-round); all pairs | top pairs.

- Band Ladder 0.924 [0.900, 0.948] | 0.918. Green Detail 0.750 | 0.899. NN run 2 0.675 [0.636, 0.709] | 0.874.
- NN run 1 0.400 | 0.629: below chance in every series (Spearman -0.18 to -0.78). It reads noise as detail.
- Run 2 sits on a flat floor on the shoulders of the stack: `mu` is about 3.0 (about 8 px, the top of its trained range)
  with scatter of about 0.05 on every frame except the 3 nearest the peak. It finds the best frame but orders shoulder pairs
  like a coin flip. Accuracy 0.59-0.68 when the owner's rating gap is below 3, 0.77 above 3; Band Ladder is 0.83 below 1
  and 0.99 above 3. Only 44 real training tiles exist at ISO 51200.
- The run 2 residual does not track brightness, noise or frame index.
- Re-reading the saved run 2 cell maps (no retraining, **optimistic**: the readings were chosen after seeing the same
  picks): 25th percentile of `mu` 0.746 | 0.893; negated mean of the sd head 0.780 | 0.679; 25th percentile of `mu` plus
  negated sd head, z-scored per series, 0.821 [0.791, 0.854] | 0.918. Equal-weight Band Ladder + that reading 0.878 | 0.925
  (worse than Band Ladder alone on all pairs). No fitted fusion was run.
- Interpretation (**guess**): the training label range tops out near 24 px and the shoulder frames of a stack are
  beyond or at that edge with little informative detail left, so the network has no gradient to order them. Pair-based
  training and a wider label range should help most.

## 3. Ground truth and data (where it lives, what it means)

**Only the owner's own picks are human ground truth.** Everything labelled by Claude agents (blind raters, band-pass
curves, "physical" labels) is an agent label and says so. Never mix the two without a flag.

### 3.1 The owner's picks: the high-ISO focus stacks (the main new data)

- 23 series of 30 consecutive frames each, Canon EOS R5 Mark II, shot 2026-10-14 (`2026-October-14-highiso/`,
  R52_6178 to R52_6867). Series k starts at frame number 6178 + 30k. ISO ranges from 6400 to 51200. Each series is a
  **focus stack**: the focus distance moves through the subject, so most series have a sharpness curve with a distinct
  peak over a few frames. Frame index inside a series = file number minus (6178 + 30 k). All 690 frames use multi-point AF
  (no single AF box).
- Picks cover 20 of the 23 series (S18 none, S14 and S22 almost none); machine features exist for S00-S11 only. The RAW files live on an external SSD and are read only; they are **not** in the export (about
  45 MB each).
- The owner rated these on **square 480x480 px crops** (registered across the burst so the crops show the same scene
  area; shifts in `reg`), through the Pair Rating page: two crops side by side, "which is sharper?" answer L, R or T
  (cannot tell). Judgement budget and a stop rule (every frame graded, or 10 judgements in a row changed nothing) decide
  when a series is finished. A **top-frames round** then asked direct pairs among each series' best 6-7 frames (picks
  with note `top`, 159 picks).
- The picks file: `<magpie-data>/pairs-hiiso-state4/picks.csv`, columns
  `time,burst,a,b,pick,crop,part,reg,ms,pipeline,note`. `burst` = series key; `a`, `b` = frame names (R52_xxxx.CR3) or an
  anchor (`anchor:4.2` = synthetic blur of 4.2 px disc added to the base frame; anchors are calibration points and should
  not be treated as human pairs between two real frames without thought); `pick` is `L` (a sharper), `R` (b sharper),
  `T` (tie) or `undo` (the previous row is retracted; the viewer's replay logic in `<magpie>/field/pairs.py` is the
  reference). 1855 rows total (940 L, 806 R, 72 T, 37 undo; 159 are top-round). The file is read-only: copy it, never edit.
- Per-series cached crops: `<magpie-data>/_scratch/pairs-hiiso-local5/sNN/burst.npz` with `pix` (36, 480, 480, 3) uint8
  (the first 30 are the frames; the rest are anchors), `noise` (a, b per frame), `reg` (registration shifts), `ok`, `have`,
  `mach` (machine reading, an agent/machine value, not human), `info`.

### 3.2 The training-data export (built for this effort)

The package is finished: `<magpie-data>/_scratch/nn-train-export/` (534 MB). Read its `README.md` first (provenance, split,
protocol, what not to do); `loader.py` loads it (tested: 1669 pairs, 23 series). Builder:
`<magpie>/analysis-scripts/hiiso_rank/10_export_training.py`, picks parser `picks_util.py` (undo handled, last verdict of a
pair wins).

- `pairs.csv`: `series,a,b,label,weight,top,n_votes,conflict,iso`, 1669 judged pairs (159 top-round, 15 with conflicting
  verdicts). `a`, `b` are image indices in a series: 0-29 frames, 30-35 synthetic blur anchors (the sharpest frame blurred
  with discs of 1.5, 2.1, 3.0, 4.2, 6.0, 8.5 px; images only in `crops`, no RAW planes). `label` 1 = `a` sharper, 0 = `b`
  sharper, 0.5 = tie; `weight` 1 for decided pairs, 0.5 for ties.
- `series.json`: ISO, frame names, per-frame ok flag, noise line (a, b) and registration shift.
- `crops/sNN.npz`: `pix` (36, 480, 480, 3) uint8 rendered crops (what the owner looked at), `ok`, `noise`.
- `planes/sNN.npz`: `g1`, `g2` (30, 271, 271) uint16, the two green Bayer planes of the same square plus a 32 sensor px
  margin (the rated square is the central about 240 x 240 plane px), black level removed. This is the network input of
  the earlier runs. 672 frames exported with no error.
- Not in the package: the earlier field Pair Rating set P (46 bursts, 2768 pick rows); its crops exist only in the owner's
  state folder and need a separate rebuild from RAW.
- Coverage: picks exist for 20 of the 23 series (S18 has none; S14 and S22 have almost none). Cached machine features
  exist only for S00-S11, so all scorer comparisons in this note use those 12 series.

Important mismatch to know about: the owner **judged the display crops** (rendered RGB, 480 px), while the earlier networks
read the **RAW green planes** (noise-normalised). Pairs and crops line up in the export, so either input can be tried, but
the label was produced by a human looking at the rendered, 1:1 pixels. At high ISO the rendered crop already carries the
camera's denoise look; RAW readings beat rendered readings in every earlier test, but this has never been tested for a
learned scorer trained on the picks.

### 3.3 Other labelled data (check provenance before use)

- Pair Rating set 2026-10 (`<magpie-data>/pair-sets/rate-2026-10.json`, `README.md`): 46 field bursts (park1, park30sep,
  cam0929 shoots; ISO 400-12800, 500-1000 mm; birds, cats, a horse) with the owner's pair picks from an earlier session
  (**human**, 2810 picks, about 39 usable bursts, 377 frames in set P). Where the picks and crops sit: ask the owner or look
  at `analysis-scripts/nn/eval.py --help` (`frames_u.csv`, picks file defaults under `<magpie-data>`).
- The 854 set (G): the owner's grades sharp / slight / soft / verysoft on 854 frames, 47 bursts (**human**), table
  `<magpie-data>/_scratch/nn-design/tables/G.csv`, and the near-miss set N, `tables/N.csv`. Columns
  `path, burst, iso, grade, p, box_cx, box_cy, box_w, box_h` (`p` is the merged11 probability; the box is in crop px).
- S06 (a high-ISO series): the owner's ranking: frames ranked #7-#13 are sharp, #22-#29 blurry. Usable as a coarse label.
- High-ISO focus-ladder sets, `<magpie-data>/pair-sets/hiiso-2026-10-14.json` and `...-labels.csv`: item, path, stack,
  scene, ISO, `c_px_signed` = signed blur-disc diameter in px from the lens focus distance (physical, **agent-made**
  label, not human). Same family as the run-2 real tiles.
- Synthetic: the run-1 generator (design note section 3, quincunx blur; per-plane blur is wrong, see there).
- Controlled focus stacks with known distance (`stack0929`) exist in the raw archive; the owner may shoot new ones.

### 3.4 Machine scores you can use as inputs, baselines or distillation teachers

`mg_p` (Fusion Score, calibrated probability, from `<magpie>/field/merged.py`), `gd_z`/`gd_rel` (Green Detail),
`bl_rel` (Band Ladder, `field/bandladder.py`), `lib_p` (library fallback), RAW Detail, RAW Edge Width. Cached feature
tables for the high-ISO series: `<magpie-data>/_scratch/hiiso-rank-test/feat-all/features.csv` (S00-S06) and
`feat-c/features.csv` (S07-S11). They are test baselines, not labels. Note that `mg_p` is absent on all the multi-AF
high-ISO frames (a runtime limitation under repair), so a fair comparison there uses Green Detail and Band Ladder.

## 4. The measurement physics (why this is hard)

Full model in the design note section 2. The short version:

- The RAW green plane value is G = [scene * system PSF * extra blur] sampled on the green quincunx + noise with variance
  `a m + b` (Poisson-Gaussian; a and b are measured per frame from the image and the optical-black strip).
- The "system" blur (OLPF about 1 px, pixel aperture, diffraction at the f-number, the lens) is the same for all frames of
  a burst. The extra blur (defocus, motion) is what the network must estimate **relative to the other frames in the
  burst**.
- At ISO >= 6400 the noise dominates the fine-detail band; edge and high-frequency readings fall into the noise floor.
  The hand-built Band Ladder works because it uses frequency bands where the signal still exceeds the noise.
- A learned scorer can confuse three things that humans separate: contrast of the subject, amount of fine texture, and
  true blur. Inside a focus stack the **subject is tilted** (a twig at an angle), so different areas are sharp in
  different frames; the owner reported judging the "sharpest area" in some series and the "overall" subject in others.
  The scorers peaked 3-4 frames earlier than the owner's BT peak in three series (S09, S10, S11), but at 1:1 inspection the
  owner agreed the scorer's peak was sharper. Per-series peak locations from sparse picks are noisy; do not train a
  regression on a "peak frame" derived from sparse picks. Train on the pairs.

## 5. What to build (the task for you)

### 5.1 Goal

Design a training experiment (data split, model, loss, code) for a sharpness scorer, to be run on a larger PC (a GPU with
at least 12-24 GB is assumed; ask the owner). Targets:

1. Pairwise accuracy on the owner's picks higher than the best hand-built scorer in each ISO band, with the CI clear of 0
   on a leave-one-series-out evaluation.
2. Best-frame hit (hit1 and hit3) on the stacks no worse than Green Detail and Band Ladder (0.83 / about 0.92-1.00).
3. No loss against `merged11` AUC 0.929 on the 854 set at normal ISO (a regression guard, not the main target).
4. Output a single scalar per crop; fully convolutional preferred so the same weights run on any crop size. Runtime
   budget: at most about 20 ms for a 480 px crop on one CPU thread with onnxruntime, so a network of up to a few hundred
   thousand parameters. A larger network is acceptable **only as a teacher** for distillation into the small one.

### 5.2 Constraints on the final model

- Exportable to ONNX (opset 17 or lower, no custom ops), CPU inference with onnxruntime, Linux and Windows. No GPU-only
  operations. PyTorch is acceptable for training only; runtime code is numpy plus onnxruntime.
- Noise conditioning: (a, b) or ISO may be an input. The camera and lens vary; do not hard-code a camera table.
- The scorer must be subject-agnostic (birds are the main data, but cats and horses occur).

### 5.3 Ideas that are worth testing (all **guesses**, ordered by my belief, most promising first)

1. **Train on the owner's pairs directly** (the diagnosis above ranks this first; the sparrow's estimate is the largest expected gain) (Bradley-Terry / Davidson-ties logistic loss on score_a - score_b, weight =
   votes, ties as 0.5). The synthetic-blur runs ranked the wrong thing; the pairs are the target itself. Start from the
   run 2 weights (`best.pt` under `<magpie-data>/_scratch/nn-design/run2/`) and fine-tune, and also train from scratch.
2. **Noise-aware inputs**: ISO or (a, b) as an extra channel, per-ISO-band normalisation, FiLM conditioning.
3. **Band-ladder features as extra input channels** (the band-limited energies that make Band Ladder work at high ISO),
   or distillation from Band Ladder / Green Detail on the unlabeled frames (690 high-ISO frames and the 1.7 GB of real
   tiles) with the owner's pairs as the fine-tune signal.
4. **Synthetic noise and blur augmentation at matched ISO** on the pair crops (add blur plus noise to a crop and keep the
   order; this creates unlimited ordered pairs from each pick).
5. **Hard-pair mining** near the peak of each stack, where the top-round pairs are, and weighting by vote count.
6. **Burst-relative inputs**: the frame together with the burst's median or best frame (the model scores the difference).
   The earlier note judged a true pair network as risky because it needs registration and gives no per-frame number.
7. Extend the synthetic D range beyond 24 px and add shoulder ranking pairs (the run 2 floor, section 2.5).
8. Tile-level training with inverse-variance pooling as before (architecture A), with the new loss.

### 5.4 What not to do

- Do not use random frame-level splits. Frames in a burst are near-duplicates and share noise, exposure and pose; a random
  split leaks. Split by **series** (leave-one-series-out or 5 folds by series) for the stacks and by burst for the field
  sets. The previous runs kept the 46 test bursts out of training for this reason.
- Do not use ISO (or the noise level) as the only available cue; inside a series ISO is constant, so it cannot help the
  within-series order, but across series it correlates with everything. Report within-series metrics only.
- Do not train on the machine labels of the 854 set or near-miss set and then evaluate on them (circular).
- Do not treat anchor pairs as ordinary frame pairs; the anchor's blur is a nominal disc diameter and the Pair Rating
  per-plane blur understates the blur for beyond-Nyquist content (design note 3.3).
- Do not read or write the owner's live ratings file; the picks export is the only human source for training.
- No agent label may be presented as human ground truth in any report.

## 6. Evaluation protocol (use exactly this so numbers compare)

- Metric 1: **pairwise accuracy** on the owner's non-tie picks, with ties excluded and reported separately. Aggregate per
  series and report the mean over series; report the pooled number too.
- Metric 2: **best-frame hit**: the scorer's top-1 (hit1) and top-3 (hit3) contains a frame the owner's pairs rate as best
  (use the top-round pairs for each series; 12 series with rated top frames).
- Metric 3: paired differences against the baselines **on the same rows**: Green Detail, Band Ladder, NN run 2.
- Confidence intervals: bootstrap over **series** (resample series), 2000 draws, 95 %. Pick-level bootstrap is optimistic
  because picks share frames; say which one is shown. The sample is small (12-13 series, 700-1000 non-tie pairs).
- ISO bands: < 1600, 1600-5000, >= 6400. The high-ISO stacks are all >= 6400, so a band table on them is not possible; use
  ISO within the series (6400, 12800, 25600, 51200) separately.
- Use leave-one-series-out for any fit with more than a handful of parameters, and for any hyper-parameter choice.
- Test the test: show that a known-good scorer (Band Ladder) scores clearly above chance and a scorer fed shuffled frame
  order scores 0.5, on the identical pair list.
- Report the baselines in the same table: Green Detail, Band Ladder, `mg_p` where available (with the missing frames
  flagged, not ranked lowest).

## 7. Deliverables back to the owner

1. A short design (what to train, with which loss, which split), before any code.
2. Training script (PyTorch) and an evaluation script, runnable by the owner with a single command each; seeds fixed;
   resumable; logs of train and validation curves.
3. The trained `model.onnx` plus the weights (`best.pt`), the config, and a results table in the format of section 6, with
   CIs. The owner returns the files to the project machine for independent scoring by the project's own `eval.py`.
4. A written list of every assumption about the data that you could not verify.

## 8. Facts to keep straight

- Human labels: the owner's pairs (high-ISO series, the earlier field Pair Rating set, grades on the 854 and near-miss sets).
  Agent labels: physical ladder labels, DPRaw disparity labels, the `mach` readings, the earlier "blind rater" sets.
- The high-ISO stacks are focus stacks with a real peak: a scorer should find a distinct maximum a few frames wide. The
  owner's tilted subject means that different parts of the subject are sharp in different frames; do not assume a single
  sharp location.
- The camera is a Canon R5 Mark II (stacked sensor, CRX codec; C-RAW on the earlier shoots), the lens is a long telephoto
  (500-1000 mm effective). Pixel pitch about 4.4 micrometres; green plane Nyquist is the quincunx diamond |fx| + |fy| < 0.5
  cycles per sensor px.
- Public repository: no absolute local paths, serial numbers, owner names or GPS may go into code or documents you
  produce.
