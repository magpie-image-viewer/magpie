# NN run_pairs evaluation on the owner's picks (2026-10-15)

Goal: check the Gemini-authored handoff (`notes/2026-10-15-nn-model-handoff.md`) claim that `run_pairs` beats Band Ladder
(`bl_rel`), Green Detail (`gd_z`) and `mg_p` on the owner's human picks. Spike, no runtime change. Labels are the owner's picks
(`magpie-data/_scratch/nn-train-export/pairs.csv`, built from `pairs-hiiso-state4/picks.csv`); no agent label is used.

Scripts (throwaway): `analysis-scripts/nn/runpairs_eval.py`, `analysis-scripts/nn/runpairs_extra.py`. Outputs:
`magpie-data/_scratch/nn-runpairs-eval/{hiiso.txt, hiiso/, extra.txt, p-registered.txt, p-g-n.txt}`.

## Facts reconstructed

- Validation series (the only held-out data) are 8, 9, 10, 11 (default `--val-series` of `train_pairs.py`, one series per ISO:
  12800, 25600, 51200, 6400). Training: every other series with picks (0-7, 12-17, 19-21, 20 series in all with picks; series 14 has 8 pairs).
- Best epoch 119 was chosen by the maximum of `val_acc` over 300 epochs on those 4 series (log: val_acc 0.8359 at epoch 119,
  0.8163 at epoch 200 and 0.8203 at epoch 300). The held-out number is therefore optimistic by about 0.01-0.02.
- Reproduced exactly from the ONNX with the handoff recipe on the export planes: all 1108 decided pairs 0.8881, top-round 159 pairs
  0.9308, val 0.8359, val top-round 0.898 (49 pairs), train 0.9038 (log train_acc at epoch 119). So 0.8881 is 76 % train rows.
- Top-round pairs exist only for series 0-11 (159 pairs); series 12-21 have none.
- Frames with `ok = 0` (not registered) are not scored by the net and not in the picks table of the baselines.
- Cached baselines (`bl_rel`, `gd_z`, `gd_rel`, `mg_p`) exist for series 0-11 only (`_scratch/hiiso-rank-test/feat-{all,c}/features.csv`).
  The CR3 of the training series are not available now, so series 12-21 have the net only.
- `mg_p` coverage (frames where it exists): val 96 of 256 pairs (0.38), series 0-7 102 of 517 (0.20), all 0-11 198 of 773 (0.26).
  It is a counterfactual reading (the viewer gives no `mg_p` to multi-AF frames; see `01_features.py`).
- The handoff table row "Green Detail 0.7500" is `gd_z`, "Band Ladder 0.924" is `bl_rel`, both on series 0-11 (773 pairs), not on the
  1108 pairs the net's 0.8881 covers (series 12-21 have no baseline). The headline compares different rows.

## Held-out series 8-11 (net never trained on them; pairwise accuracy, series bootstrap 95 % CI over 4 series, 4000 draws)

All 256 decided pairs, same pairs for every scorer:
- run_pairs 0.836 [0.818, 0.863]; Band Ladder 0.895 [0.857, 0.935]; Green Detail (gd_z) 0.785 [0.757, 0.820]; run 2 0.695 [0.651, 0.724].
- net - Band Ladder -0.059 [-0.114, +0.004]; net - Green Detail +0.051 [+0.030, +0.067].
- `mg_p` (covered 96 pairs): covered rows only: net 0.896, Band Ladder 0.865, Green Detail 0.854, `mg_p` 0.646 [0.457, 0.820];
  net - `mg_p` +0.250 [+0.120, +0.420]. Missing counted 0.5 over all 256: `mg_p` 0.555 [0.482, 0.612].
Top-round, 49 pairs: net 0.898 [0.796, 0.964]; Band Ladder 0.796 [0.531, 0.958]; Green Detail 0.837; run 2 0.816;
net - Band Ladder +0.102 [+0.000, +0.265]; net - Green Detail +0.061 [+0.000, +0.127]. `mg_p` covered 38 pairs: 0.763; missing 0.5 over 49: 0.704.
Per ISO (one series each, so a series bootstrap is degenerate; pair-level CI shown, optimistic):
- 6400 (S11, 58 pairs): net 0.879, Band Ladder 0.845, diff +0.034 [-0.069, +0.121]; top-round 12 pairs net 0.750 vs 0.417.
- 12800 (S08, 70): net 0.814, Band Ladder 0.943, diff -0.129 [-0.229, -0.029].
- 25600 (S09, 75): net 0.827, Band Ladder 0.867, diff -0.040 [-0.133, +0.053].
- 51200 (S10, 53): net 0.830, Band Ladder 0.925, diff -0.094 [-0.189, +0.000].
Four series is too few for a decision; the paired differences have no power at ISO level.

## Training series 0-7 (net trained on them; baselines cached), 517 pairs, 8 series

- net 0.894 [0.873, 0.918]; Band Ladder 0.938 [0.912, 0.965]; Green Detail 0.733; run 2 0.685; net - Band Ladder -0.044 [-0.071, -0.020];
  net - Green Detail +0.161 [+0.108, +0.215]. Top-round 110 pairs: net 0.945, Band Ladder 0.973, Green Detail 0.927.
- `mg_p` covered 102 pairs: net 0.951, Band Ladder 0.980, `mg_p` 0.725; missing 0.5: 0.544.
- Series 0-11 pooled (773 pairs, contains the training rows, optimistic for the net): net 0.875 [0.852, 0.899], Band Ladder 0.924 [0.900, 0.948],
  Green Detail 0.750 [0.703, 0.796]; net - Band Ladder -0.049 [-0.078, -0.023]. Top-round 159 pairs: net 0.931 [0.888, 0.968], Band Ladder 0.918
  [0.820, 0.981], diff +0.013 [-0.037, +0.079].
- Per ISO on series 0-11 and the net-only table over all 20 series: see `hiiso.txt` (series-level CIs need at least 3 series per cell; most cells have 1-2).
- Net alone on training series 12-21 (no baseline available): 0.57-0.97 per series, pooled pairs 852 (see per-series table in `hiiso.txt`).

Test of the test: shuffling frame order inside each series gives 0.500 (sd 0.017, 200 draws) on the same pairs; Band Ladder is 0.924, far above chance.

## Combination test, leave-one-series-out logistic on [bl_rel, gd_z, net] (features z-scored per series, ridge 1.0, no intercept)

- Fit on the other 3 val series, test on the held-out one (clean for the net, tiny fit set), 256 pairs: Band Ladder alone 0.895; + gd_z 0.902;
  + net 0.898; + gd_z + net 0.906. Differences to Band Ladder alone: +0.008 / +0.004 / +0.012, every CI spans 0 (4 series).
- LOSO over series 0-11 (net trained on 0-7: optimistic): Band Ladder 0.924; + net 0.917 (-0.006 [-0.015, +0.001]); + gd_z + net 0.917.
- No evidence that the net adds to Band Ladder.

## Normal-ISO sets (RAW read from the local raws; eval.py protocol, burst bootstrap 95 % CI, 2000 draws)

Leakage: run_pairs was fine-tuned only on the high-ISO picks (series 0-21), so P, G and N frames were not in its own training. Its start
point, run 2, was built with P, G and N bursts excluded by design (prep scripts take them as `--exclude`; not re-verified here).
- P pair picks, registered crop (paired_ladder.py, 1198 pairs 39 bursts, 1241 for the linear control): net 0.731 against merged11 0.780
  (-0.049 [-0.127, +0.023]); vs merged11 + Registered Green Detail 0.800 (-0.068 [-0.146, +0.000]); vs Registered Green Detail 0.803
  (-0.072 [-0.144, -0.009]). ISO >= 6400 (349 pairs, 15 bursts): +0.059 [-0.018, +0.139] vs merged11. ISO 1600-5000: -0.117 [-0.249, +0.006].
  Run 2 on the same protocol was 0.784 pooled, so run_pairs is worse at normal ISO than run 2.
- P pair crop (1381 pairs, 40 bursts): net 0.703 vs merged11 0.760 (-0.057 [-0.133, +0.024]); vs linear control 0.843 (-0.140 [-0.205, -0.078]).
- G (854 set, 835 frames scored, 4 rows left out: RAW not found): AUC net 0.761 vs merged11 0.929, diff -0.168 [-0.287, -0.076]; ISO 1600-5000
  0.807 vs 0.919 (-0.111 [-0.194, -0.051]); ISO >= 6400 0.833 vs 0.934 (-0.101 [-0.214, -0.018]). The ISO < 1600 band printed nan for the net (50 frames; not investigated).
- N near-miss (208 frames, 14 bursts): within-burst pair accuracy net 0.726 vs merged11 0.846 (-0.120 [-0.253, -0.017]).
- The regression guard of the handoff (do not use below ISO 6400 as the sole scorer) is confirmed: the net loses clearly at normal ISO.

## Timing

onnxruntime CPU, 480 px crop (plane 272 x 272), `time.perf_counter`, 50 runs after 5 warm-ups (`runpairs_extra.py`): 8 threads median
3.8 ms; 1 thread median 20.3 ms, min 11.3 ms (the spread suggests machine load; handoff says 12 ms, the minimum matches).

## Unverified and caveats

- Baseline windows (`pairs-hiiso-local4` registered crop) and net windows (export planes, local5 geometry) are the same rated square but come
  from two exports; the net's run 2 reading here (0.688) differs slightly from the earlier 0.675 for that reason.
- Val is 4 series (one per ISO); ISO-level CIs are not reliable. Training-series rows are not held out.
- The `mg_p` values are the cached counterfactual (rated window as the AF box), covering 26 % of the pairs.
- Series 12-21 have no baseline; the CR3 are unavailable.

Commands (from the worktree, with the `agent-env.sh` variables plus `MAGPIE_DATA`):
`python analysis-scripts/nn/runpairs_eval.py --export <export> --feat feat-all/features.csv feat-c/features.csv --onnx run_pairs=<model.onnx> run2=<run2 model.onnx> --out <out>`;
`python analysis-scripts/nn/runpairs_extra.py --onnx <model.onnx> --export <export> --feat ... --frame-scores <out>/frame_scores.csv`;
`python analysis-scripts/nn/paired_ladder.py <model.onnx>` and `paired_eval.py <model.onnx>` (P registered and pair crop, G, N).
