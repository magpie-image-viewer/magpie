# TabICL prototype: pairwise, level and u_geo targets (2026-10-20)

Research prototype. Not runtime code. Branch eagle-tabicl.

## Verdict
TabICL v2 runs on CPU and works, but on the same inputs as merged14 it ties it (pair agreement -0.1 [-1.7, +1.5] pp). The pairwise gain over merged14 (fit sets +6.1 [+3.8, +8.1] pp, mostly H +10.6) comes from the extra readings (cut, gd_z, bl_rel), not from the model, and not from EXIF or burst position. A numpy ridge multinomial on the same features gets +3.4 [+1.8, +5.1] of it; TabICL adds +2.6 [+0.7, +4.4] over that, concentrated at ISO >= 6400 and H. On the held-out V scenes (72 decisive pairs) there is no detectable gain (+1.4 [-5.6, +8.5]). Level target: ties a numpy logistic. u_geo regression: a plain ridge beats it. TabICL is better calibrated on the fit sets (ECE 1.1% vs 5.3%), not on V. Shipping as is: not viable (see below). Kill: do not adopt unless a gain over the numpy multinomial holds on V or on new scenes.

## Setup
- venv and HF cache under magpie-data/eagle-tabicl (not in the repo). CPU, taskset -c 4-7, python -I.
- Model: TabICL v2 classifier/regressor checkpoint, 27.55 M parameters. Code and weights licence: check the package and the Hugging Face model card before any redistribution (the weights were not committed, no licence text is reproduced here; the package metadata says the code is open source).
- Ground truth: owner pair picks (human) for H, C, P, R, V incl. can't-tell as class 2; owner grades (human) for levels, N plus the revived 854 set G (local part only, 91 of 854 frames present, so 225 frames in total); u_geo is agent-derived.
- Folds: LOSO by scene on the merged14 harness; context = training scenes only; V never in the context; one V fold with the all-fit context. picks.csv of the reserved state dir not read.

## Pairwise table (decisive picks, agreement %)
| group | n | merged14 | numpy ridge | TabICL |
|---|---|---|---|---|
| H | 1108 | 82.9 | 89.3 | 93.5 |
| C | 323 | 91.0 | 93.8 | 93.8 |
| P | 47 | 95.7 | 97.9 | 93.6 |
| R | 902 | 72.5 | 72.6 | 74.6 |
| fit (H+C+P+R) | 2380 | 80.3 | 83.7 | 86.4 |
| V (V1+V2) | 72 | 70.8 | 70.8 | 72.2 |
| ISO < 1600 (fit) | 262 | 87.4 | 87.8 | 88.5 |
| ISO 1600-5000 (fit) | 561 | 81.6 | 80.7 | 83.1 |
| ISO >= 6400 (fit) | 1557 | 78.6 | 84.1 | 87.2 |

Paired burst bootstrap, TabICL minus merged14 (pp): fit +6.1 [+3.8, +8.1]; H +10.6 [+7.6, +13.5]; C +2.8 [+0.4, +5.1]; P -2.1 [-12.5, +8.3]; R +2.1 [-0.8, +5.1]; V +1.4 [-5.6, +8.5]; ISO < 1600 +1.1 [-1.6, +3.7]; 1600-5000 +1.4 [-1.7, +4.2]; >= 6400 +8.6 [+5.7, +11.2].
TabICL minus numpy: fit +2.6 [+0.7, +4.4]; H +4.2 [+1.9, +6.8]; C 0.0; P -4.3 [-9.5, 0.0]; V +1.4 [-5.0, +7.1]; >= 6400 +3.1 [+0.2, +5.5].
Caveats: gd_z and bl_rel were partly fitted on H and R pairs, so the H gain is not clean held-out. The merged14 stack arm has a second-order leakage (its stage A was fitted on all rows); V is the only clean set and is small (72 pairs, CIs about +-7 pp).

## Ablation
- TabICL with exactly the merged14 inputs: -0.1 [-1.7, +1.5] vs merged14.
- Dropping burst position, EXIF, or extra readings from the numpy arm: no measurable change from position or EXIF; the gain tracks the added readings (consistent with KNOWLEDGE 5as: +cut +1.2, +GD/BO +4.4).

## Calibration (3-class, fit sets, n = 2634 rows)
| arm | Brier | log loss | ECE | tie pred | tie obs |
|---|---|---|---|---|---|
| numpy | 0.121 | 0.394 | 5.3% | 10.2% | 9.6% |
| TabICL | 0.095 | 0.300 | 1.1% | 10.4% | 9.6% |
On V (99 rows): TabICL ECE 12.5%, numpy 11.8%; predicted tie share 8.3% vs observed 27.3% (both under-predict can't-tell on new scenes). Accuracy at coverage (fit): TabICL 100/80/60/40% = 86.4/92.6/97.3/99.3; numpy 83.7/89.8/93.6/95.6. Fit-set calibration is cross-scene (LOSO), so it is real, but V shows it does not carry over to the cannot-tell rate of new scenes.

## Context size
Sweep run on V only: too small a context (250 rows) is poor, a plateau from about 500 rows on. V is 72 pairs, so the sweep is noisy; no numbers are claimed beyond the plateau.

## Cost (4 threads, 5268 context rows, 28 columns)
| arm | fit | predict per row | per pair (with swap) |
|---|---|---|---|
| numpy ridge | 0.02 s | ~0 | ~0 |
| TabICL ne=1, no kv cache | 0.22 s | 40.8 ms | 81.5 ms |
| TabICL ne=1, kv cache | 9.7 s | 1.5 ms | 3.0 ms |
| TabICL ne=4, no kv cache | 0.6 s | 130 ms | 260 ms |
| TabICL ne=4, kv cache | 28 s | 5.1 ms | 10.1 ms |
Context encoding is the one-off fit cost with the kv cache.

## Shipping
Not viable as is: needs torch at runtime (project rule: numpy and C++ only), the model reads a context set at inference (the context must ship and be encoded), and the weights need a licence check. An ONNX export was attempted once (torch exporter, dynamic axes); the forward pass works, the export stopped because the onnx package is not installed in the venv. Not pursued: the gain over a numpy ridge does not justify it. A distillation into the numpy ridge with the added readings is the cheaper route.

## Level target (labels: owner grades, human)
Leave one burst out, 225 frames (N 134 + G local 91; level counts sharp/likely/soft/very soft 160/49/16/0, i.e. very soft never occurs).
| arm | acc | within-1 | MAE | AUC(P sharp) |
|---|---|---|---|---|
| merged14 fixed bands | 35.6 | 64.9 | 1.14 | 0.536 |
| numpy logistic | 70.7 | 94.7 | 0.48 | 0.687 |
| TabICL | 70.2 | 96.9 | 0.46 | 0.711 |
TabICL minus numpy accuracy -0.4 [-4.5, +4.0]. Majority class on G alone is 71%, so accuracy here is barely above the prior. The merged14 arm is not comparable (crop mismatch with the grading crops, overlap with the pair fit); do not read the +35 pp as a model gain. G was revived by the owner as supplementary; its crop and the "slight" grade mapping are assumptions.

## u_geo regression (label: agent-derived, H and C, 823 frames, 15 scenes)
| arm | MAE log2 px | within-burst Spearman | 80% interval coverage | width |
|---|---|---|---|---|
| merged14 linear map | 1.19 | 0.895 | 74.4% | 3.50 |
| ridge | 0.71 | 0.921 | 71.6% | 1.84 |
| TabICL quantiles | 0.94 | 0.924 | 42.6% | 1.36 |
TabICL minus ridge MAE +0.24 [+0.05, +0.45] (scene bootstrap): worse. Its 80% interval covers 42.6%: overconfident.

## Provenance
Checked numerically: all tables (scripts in notes/eagle/proto/2026-10-20-tabicl-*.py). Derived only: the leakage caveats. Guess: why TabICL beats numpy at high ISO (non-linear interaction of cut with ISO).

## Open
- A held-out set of new scenes would decide whether the +2.6 over numpy is real; V cannot.
- Can't-tell share is under-predicted on V; a tie-specific feature (burst spread) is untested.
