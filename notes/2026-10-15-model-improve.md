# Improving the sharpness NN: diagnosis, ideas, training export (2026-10-15)

Spike by sparrow, branch `model-improve`. No runtime code changed. Labels used for all numbers below are the HUMAN picks of the
high-ISO Pair Rating (`pairs-hiiso-state4`, 1669 pair judgments after undo and de-duplication, 159 of them in the top round).
Scripts: `analysis-scripts/hiiso_rank/` files `picks_util.py`, `10_export_training.py`, `11_nn_diagnose.py`,
`12_nn_aggregators.py`, `13_nn_combo.py` (throwaway; pandas and onnxruntime are used because `analysis-scripts/nn` and `hiiso_rank`
already use them). Raw printouts: `$MAGPIE_DATA/_scratch/model-improve/` (`agg.txt`, `combo.txt`, `diag/`).

Scope note: the brief said 13 series; the picks cover 20 of 23 series (S18 none, S14 and S22 almost none). Cached features of NN,
Band Ladder and Green Detail exist for series 0-11 only, so every model comparison here uses series 0-11: 773 decided
frame-vs-frame pairs, 159 of them top-round. Series 12-22 have picks but no cached features.

## 1. Diagnosis of the NN

Pairwise accuracy (winner reads higher), series bootstrap 95 % CI, series 0-11:

| reading | all pairs | top-round pairs |
|---|---|---|
| Band Ladder | 0.924 [0.900, 0.948] | 0.918 |
| Green Detail | 0.750 [0.703, 0.796] | 0.899 |
| NN run 2 | 0.675 [0.636, 0.709] | 0.874 [0.795, 0.942] |
| NN run 2 from scratch | 0.644 | 0.893 |
| NN run 2 seed 1 | 0.595 | 0.906 |
| NN run 1 | 0.400 [0.353, 0.445] | 0.629 |

- Run 1 is below chance (anti-correlated with the user order in every series, Spearman -0.18 to -0.78). It reads noise and
  rims as detail. Already killed.
- Run 2 works near the peak and fails on the shoulders. Its score (minus the mean of mu = log2 of the blur diameter) sits on a
  flat floor of about -3.0 (mu about 3 = 8 px, the top of the useful part of the training range) with noise of about 0.05 on every
  frame except the three nearest the peak. Band Ladder changes smoothly over the whole sweep. So the net picks the best frame
  (hit1 0.83, the same as Green Detail; Band Ladder 0.75) but orders shoulder pairs like a coin flip.
- By how far apart the user rated the frames (Bradley-Terry gap of the user's picks): run 2 is at 0.59-0.68 for gaps below 3 and only
  0.77 above 3; Band Ladder 0.83 below 1 and 0.99 above 3.
- By ISO: run 2 0.64 at 6400-12800, 0.72 at 12800-25600, 0.71 at 25600 and above. The real training tiles hold only 44 tiles at
  ISO 51200 (train: 6852 below 1600, 260 at 1600-5000, 2975 at 6400, 2581 at 12800, 1849 at 25600).
- The NN residual after the user's order does not track brightness, noise level or frame number (mean rho +0.10, +0.01, +0.12),
  so it is not a simple brightness or noise shortcut.
- 212 of 773 pairs: NN wrong and Band Ladder right (10 of them top-round). The reverse is 20 pairs (3 top). Worst top pairs: S03
  frames 6, 10, 5 against frame 1 (Band Ladder +7 to +9, NN about -0.2), S01 12 vs 14, S00 23 vs 26.
- Roughness near the peak (rms step in sd units, 10 frames around the peak): Band Ladder 0.65, NN 0.75-1.4.

## 2. Training data inventory (what exists, what the nets used)

- Run 1 bundle: 242 sharp source crops, synthetic quincunx blur, 130 bursts with machine blur labels. D log-uniform 0.7-12 px.
- Run 2 real tiles (agent physical labels, not human): focus ladders `card-1014` (85 stacks, 3202 labelled frames, ISO 100-51200,
  f/2-11, 50 and 400 mm) and `card-1014b` (33 stacks, 1500 labelled frames, ISO 100-25600), DPRaw disparity scenes (3).
  Package: train 14561 tiles / 7372 pairs, val 2166 / 1196, test 1547 / 648. CAP_PX 24, D_MIN 2.0.
- Human test sets, never in training: the 854-frame graded set (grades), the Pair Rating P set (46 bursts, 2768 pick rows, 377
  frames in the u-fits), the 6-stack high-ISO set (physical ladder labels).
- Not used by either run: `stack0929` (388 frames, 8 stacks, 400 mm, ISO 12800; agent band-pass-curve labels, no known focus
  distance; kept until new controlled stacks exist) and the new high-ISO picks (1669 judgments, the only human pair labels of
  ISO 6400-51200 on whole scenes).
- The new high-ISO picks are the best unused training signal: human, pairwise, in the ISO range where the net is weakest.

## 3. Cheap tests run (all on existing outputs of run 2, no retraining)

`12_nn_aggregators.py` re-reads the saved cell maps of run 2 (mu, s = log sd, motion logit) in other ways. `13_nn_combo.py` adds
z-scored readings (z-score inside the series, no label used, equal weights, nothing fitted). Pairwise accuracy, all | top:

| reading (run 2) | all pairs | top pairs |
|---|---|---|
| mean mu (shipped) | 0.675 | 0.874 |
| 25th percentile of mu | 0.746 [0.712, 0.780] | 0.893 |
| mean of min(mu, 3.2) | 0.727 | 0.887 |
| fraction of cells with mu below 2.5 | 0.726 | 0.868 |
| mean s (negated) | 0.780 [0.739, 0.819] | 0.679 [0.516, 0.806] |
| sharpest 5 % of cells by s | 0.763 | 0.692 |
| q25 mu + negated mean s | 0.821 [0.791, 0.854] | 0.918 [0.851, 0.970] |
| Band Ladder | 0.924 [0.899, 0.947] | 0.918 [0.821, 0.982] |
| Band Ladder + q25 + s | 0.878 [0.861, 0.899] | 0.925 [0.873, 0.963] |
| Band Ladder + mu | 0.850 | 0.887 |
| Green Detail + q25 + s | 0.814 [0.773, 0.850] | 0.937 [0.883, 0.979] |

- A different reading of the same network gains +0.07 (q25) to +0.15 (q25 plus s) over the shipped mean on all pairs, with no
  retraining. It is still below Band Ladder on all pairs (0.82 vs 0.92). On top-round pairs the combined reading is at Band
  Ladder's level; the CIs overlap, so no difference can be claimed.
- The s head alone is near-useless (0.68) on the top pairs but good (0.78) overall: it is a coarse "how blurred" reading
  that does not resolve near the peak, the mu head is the reverse. They are complementary.
- The earlier, not-negated readings (mean s without the sign, mean exp s, motion head) are below 0.5 in `agg.txt` because I took the
  sign wrong in that table: they are inverted, which is why their negation works. Treat `agg.txt` rows `mean_s`, `mean_exps` and
  `static` as sign-flipped.
- Adding the NN to Band Ladder with equal weights makes Band Ladder worse on all pairs (0.924 to 0.878 or 0.850). Equal-weight fusion
  is not the way; a fitted weight leave-one-series-out was not run (not enough time) and is the right test.
- Caveat: tuned on the same picks that score it (the choice of q25, clip, sign was made after looking at them), so these numbers
  are optimistic for the readings with a choice. The shipped mean mu was fixed before.

## 4. Ranked ideas

1. Train with the human pair picks (Bradley-Terry loss on the net's scalar reading) with leave-one-series-out folds. The 1669
   judgments (1108 decided frame pairs, 159 top) are the only human pair labels at high ISO; the failure is exactly shoulder
   ordering, which a pairwise loss targets and the NLL on a log-D prior floor does not. Expected: the largest gain. Needs the
   RAW planes (exported, see 5). Evidence: Band Ladder, a hand-built reading, reaches 0.92, so the information is in the pixels.
2. Fix the range saturation: extend the training D range up to about 30-40 px for the NLL (CAP_PX is 24, D_MIN 2.0) and add real
   ranking pairs for shoulder frames with a cap on the label. Evidence: mu is a flat floor at about 3 on the shoulders. Evidence
   for the cheap version: a reading that clips or uses the lower quartile of mu gains 0.05-0.07 without retraining.
3. Ship a better reading of the current net as a score (q25 of mu plus the s head, or the clip) as a free interim step. Gain
   +0.15 on all pairs (optimistic, see caveat); it needs a runtime change and a `MODEL_V` bump, and is not done here.
4. More high-ISO data and noise conditioning: 44 real tiles at ISO 51200 is thin, the net takes (a, b) only through the
   input normalisation. Add ISO 25600-51200 stacks and, if needed, the frame noise line as an extra channel. No test run.
5. Distil from Band Ladder: Band Ladder is 0.92 on these pairs; train the NN to predict its within-series order (no label cost,
   any burst) or feed its band energies as extra input channels. No test run; risk: the NN then only copies Band Ladder, which
   is useful only if it generalises better where Band Ladder fails (not shown).
6. Hard pair mining on near-peak frames and burst-relative inputs: lower expected gain, because near the peak the NN already
   matches Band Ladder (0.87-0.91 vs 0.92 on the top pairs).

Fusion Score side: Band Ladder is already the best single reading (0.924); its weight ramp and gate are fitted on branch
`bl-weight-fit` / `bl-noise-weight`. A combined NN plus Band Ladder reading, with a fitted weight leave-one-series-out, is the open
fusion test; the equal-weight test above says an unweighted sum hurts.

## 5. Training export

Folder `$MAGPIE_DATA/_scratch/nn-train-export/` (534 MB; built by `10_export_training.py`; no absolute path inside any file):

- `pairs.csv`: 1669 rows (series, a, b, label 1/0/0.5, weight, top, n_votes, conflict, iso) of 23 series (20 with picks).
- `crops/sNN.npz`: the 480 px rendered crops the user judged, 30 frames plus 6 synthetic blur anchors per series.
- `planes/sNN.npz`: the RAW green planes G1 and G2 of the same squares (271 x 271 plane px, uint16, black removed, 32 sensor px
  margin) and the frame noise line (a, b). 672 frames (the registered ones; unregistered frames are zero with `ok` 0). This is the
  real input of the net; the crops are for looking.
- `series.json`, `README.md` (provenance, split, protocol, what not to do), `loader.py` (numpy only; tested: loads 1669 pairs and
  23 series).

Not included: the earlier Pair Rating set P (46 bursts, 2768 rows). Its crops live only in the user's state folder; rebuilding
them from RAW needs a separate job. Also not included: the focus ladders and DPRaw tiles (`nn-run2` package already has them).

## 6. What more data would help

- Top-round pairs (hard pairs near the best frame) on more stacks and at ISO 3200-12800, ideally a second subject.
- Rate series 18 (none), 14 and 22 (few picks), so all 23 series count.
- Controlled focus stacks with a known focus distance (stack0929 only has agent curve labels), so the physical label could replace
  the agent label.
- Shoulder pairs (both frames more than 3 frames from the peak), the pairs where the shipped net is at chance.
- More ISO 51200 and 25600 stacks; also frames of different shutter speed (S07 is the off-subject case: avoid it).

## Unverified

- No retraining was done; ideas 1, 2, 4, 5 are untested. Only the re-reading and the equal-weight sums were tested.
- Readings with a choice (q25, clip, sign of s) were chosen after seeing the same picks; optimistic.
- Series 12-22 were not scored (no cached features); the numbers may differ there. Series 6, 13, 14, 20, 21, 22 used the forced
  gate in the crop export.
- The user's order inside a series is only partly observed (Bradley-Terry fit from about 60 pairs per series).
