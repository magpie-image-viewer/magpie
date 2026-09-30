# Flat-detail spike: area-coverage features against peak-edge features (2026-09-30)

Branch `flat-detail-spike` (from main 55df733). Prototype only: no runtime code changed, no version constant bumped. Scripts are in `analysis-scripts/flatdetail/` and are throwaway.

## Goal

The user's words: prioritise the detail on the flat subject over the sharp ones, for example when a hair lies over an eye, the eye sharpness should win. No neural network, only rebalance the weights.

Spider stack `coffee_stack` (30 ORF frames, always the J5 form, 0-based frame numbers): frame 14 (eyes and head sharp) should rank above frame 25 (thin hair at the back of the head). Today the Fusion Score gives about 0.90 to frame 14 and 0.95 to frame 25.

Hypothesis H: area-coverage features in place of peak-edge features rank the flat-subject frame above the thin-hair frame without losing ratings accuracy.

Decision rule (numbers only here, the spike does not decide):
- Ratings LOBO AUC not worse than merged3 by more than 0.01, paired burst-bootstrap CI lower bound above -0.02.
- Spider 14 > 25, and 14 is the stack argmax or within 1 frame.
- Within-stack AUC on area-curve agent labels does not drop.
- Kill if no candidate meets the first two.

## Label sources

- HUMAN labels: the study-table ratings (copy `merged_v2.csv`, 854 rated frames, 47 bursts) and the user's single pairwise statement "spider 14 > 25".
- AGENT LABELS (not human ratings): every stack label. The area curve (`r_p50`, RAW band-pass p50 over the box) and the mean curve (`r_e`) are agent labels made from the same kind of measurement as the RAW area feature. They are circular with any area feature.
- AGENT LABELS on a user-named region: the cats card head label, a band-pass curve on a white-cat head region. The user said focus was set on the white cat every time and to prefer eye and head over the whole body.
- Stack label: c >= 0.7 of the per-stack normalised curve.

## Features

JPEG area features (`featpass.py`): difference of Gaussians at sigma (1,2) called j1 and (2,4) called j2, 16 px cells, noise floor from the lowest 10 % of cells, net energy divided by level squared. Statistics: p25, p50, p75, p95, cov (share of cells above 3 noise variances), flat = log10((p50+1e-7)/(p95+1e-7)). Model columns (AREA): a_lp25, a_lp50, a_cov, a_flat, a_lp50b. RAW analogues `r_*` exist only to make agent labels; no candidate uses them.

## Candidates (at most 6, numpy L2 logistic, lambda 5, standardised features, unpenalised bias, Ln interaction in the main form)

- A: main = JPEG + RAW + AREA; J5 = JPEG + AREA.
- B: A without es, fa_hf, fa_ob.
- B2: A with penalty times 8 (lambda 40) on es, fa_hf, fa_ob, fa_tile75.
- C: J5 form only, JPEG + AREA (equals A's J5 form).
- C2: C without the peak features (equals B's J5 form).
- Baselines: M3 and J5 (refits), M3pub and J5pub (runtime as shipped).
- `+stk(in)` and `+stk(loso)`: stack frames added to training at weight 0.05 (label c >= 0.7 of the area curve) plus the spider pair (14 = 1, 25 = 0) at weight 1. Agent labels are in training, so these are not clean. canon_0929 stack 1 is excluded. The cats rows come from condition b.

Full-fit standardised coefficients (source `--src table`):
- M3 J5 form: fa_p +0.360, es -0.131, fa_tile75 +1.199, fa_hf +0.255, fa_ob -0.066, bias +0.643.
- C and A.j5: fa_p +0.287, es -0.021, fa_tile75 +1.240, fa_hf -0.143, fa_ob +0.039, a_lp25 +0.171, a_lp50 +0.512, a_cov +0.715, a_flat -0.179, a_lp50b -0.780.
- C2 and B.j5: fa_p +0.230, fa_tile75 +1.210, a_lp25 +0.220, a_lp50 +0.425, a_cov +0.664, a_flat -0.143, a_lp50b -0.769, bias +0.713.
- B2.j5: fa_p +0.408, es +0.209, fa_tile75 +0.622, fa_hf -0.076, fa_ob +0.027, a_lp25 +0.198, a_lp50 +0.631, a_cov +0.596, a_flat -0.230, a_lp50b -0.912.
- Main form A: es +0.227, fa_tile75 +0.909, fa_hf +0.296, lum_r2post +1.103, a_lp50 +0.318, a_cov -0.507, a_lp50b -0.356 (more in the log).
- The a_lp50b weight is negative and collinear with a_lp50 and a_cov, so it partly cancels the area terms.

## Ratings LOBO (human labels, `--src table`, 2000 burst draws, seed 0, differences paired to the baseline)

Main form, 804 rows with ISO >= 1600, 43 bursts. M3 AUC 0.8882 [0.8552, 0.9172]; ISO 1600-5000 0.907; >= 6400 0.872; pair accuracy 0.9319.

- A: 0.8832, diff -0.0050 [-0.0125, +0.0010], >= 6400 0.834, pair 0.9270.
- B: 0.8870, diff -0.0012 [-0.0090, +0.0061], >= 6400 0.847, pair 0.9256.
- B2: 0.8845, diff -0.0037 [-0.0123, +0.0056], >= 6400 0.849, pair 0.9230.
- With stack (`res_table_stk.log`, its own M3 refit as the baseline): A+stk 0.8865 (diff -0.0017 [-0.0088, +0.0052]), B+stk 0.8884 (+0.0002 [-0.0066, +0.0072]), B2+stk 0.8864 (-0.0018 [-0.0118, +0.0103]).
- 1600-5000 is 0.906 to 0.909 for all.

J5 form, 854 rows, 47 bursts. J5 AUC 0.7966 [0.6633, 0.9053]; 1600-5000 0.875; >= 6400 0.529; pair 0.8804.

- C: 0.8054, diff +0.0088 [-0.0187, +0.0352], 1600-5000 0.867, >= 6400 0.559, pair 0.8780.
- C2: 0.8161, diff +0.0195 [-0.0130, +0.0532], 1600-5000 0.873, >= 6400 0.574, pair 0.8766.
- B2.j5: 0.8064, diff +0.0098, pair 0.8847.
- With stack: C 0.8074 (+0.0107), C2 0.8177 (+0.0211 [-0.0105, +0.0557]), B2.j5 0.8071 (+0.0105).

`--src current` (fa_p from the current library build; the table fa_p has correlation 0.61 with it), sensitivity run:
- Main form: A -0.0057 [-0.0124, -0.0003], B -0.0028 [-0.0094, +0.0040], B2 -0.0051 [-0.0125, +0.0041].
- J5 form: A.j5 +0.0119, B.j5 +0.0211, B2.j5 +0.0149 (all CIs include 0).

The `<1600` ISO band has a single class and was skipped. Every candidate passes the ratings rule (difference above -0.01 with CI lower bound above -0.02).

## Spider stack (J5 form; both agent curve peaks, AGENT LABELS, are frame 15)

p at frames 14 and 25 (argmax is frame 25 for every scorer, so 14 is 11 frames short of argmax; 14 > 25 is "no" everywhere):
- M3pub 0.904 / 0.946; A and C 0.827 / 0.921; B and C2 0.846 / 0.937; B2 0.834 / 0.897.
- B2+stk(in) 0.814 / 0.834 (the smallest gap; the pair is in training).
- Other frames for M3pub: p13 0.446, p15 0.485, p16 0.396, p24 0.663, p26 0.899. All scorers: `res_es/report.md` in scratch.

Diagnosis (`spiderdiag.py`, C2): frame 25 leads because of fa_tile75 (contribution +2.44 against +0.89 for frame 14, a difference of -1.55) and the negative a_lp50b weight (-1.80 difference). The other area terms favour frame 14: a_cov +1.21, a_lp50 +0.97, a_lp25 +0.19. The raw j1 p50 is 5.57e-4 for frame 14 and 6.05e-5 for frame 25 (9 times), cov 0.64 against 0.28. So the area features do see the flat subject, but the fa_tile75 weight (about 1.2, the largest by far) and the collinear negative a_lp50b remain.

## Stack within-stack AUC (AGENT LABEL area curve, c >= 0.7, missing score ranked low, stack-bootstrap CI 2000 draws seed 1)

- 12 non-cats stacks (olympus 1, canon_new 4, canon_0929 stacks 2-8): M3pub 0.792 [0.720, 0.862]; J5pub 0.731. A 0.785, B 0.792 (diff +0.000 [-0.022, +0.018]), B2 0.781, C 0.753, C2 0.746 (diff -0.046 [-0.090, -0.003]).
- Cats stacks, condition a (camera box): M3pub 0.725; A 0.680, B 0.689, C 0.664, C2 0.677.
- Cats stacks, condition b (head box): M3pub 0.814; J5pub 0.904; C 0.903; C2 0.904; B 0.817; A 0.801; B2 0.783.
- All 18 stacks (cats a): M3pub 0.770; B 0.758 (-0.012 [-0.048, +0.013]); C2 0.723 (-0.047).
- Policy "drop" gives lower numbers (M3pub 0.619).
- Mean-curve label (AGENT LABEL): same pattern, M3pub all 18 (a) 0.838, B 0.810, C2 0.775.
- Peak-frame error against the area curve, all 18 (cats a): M3pub 11.8, A 9.7, C 9.0, C2 9.2; cats b: M3pub 9.8, C 6.7.
- With-stack variants raise canon_0929 (B2+stk(in) +0.026) but those stacks are in training.

## Cats card (6 Canon focus-bracket stacks, 300 frames)

S1 R52_0540..0589 ISO 400; S2 0591..0640 ISO 100 (S1, S2: small 192 px box on the white cat); S3 0642..0691 ISO 100; S4 0693..0742 ISO 12800; S5 0744..0793 ISO 1600; S6 0795..0844 ISO 500 (S3 to S6: large zone box on the black cat, used as a noise check).

Head-label peak (AGENT LABEL on a user-named region): S1 2, S2 11, S3 13, S4 18, S5 15, S6 13. Camera-box label peaks for S3..S6: 21, 28, 28, 27.

Condition a (camera box as the product runs), pick / error:
- M3pub: 1/1, 10/1, 30/17, 48/30, 30/15, 30/17; S3..S6 spread 18 frames; mean error 13.5.
- B: same except S4 21/3, spread 9, mean 9.0. C and C2: S4 29/11, spread 1, mean 10.3. B2: S3 29, S4 16/2, spread 14, mean 8.7.
- Plane check (tolerance 2 frames): S3 neither; S4 neither for M3pub and B, black for J5pub, C, C2, white only for B2; S5 black for all; S6 neither. This condition mostly tests subject choice (the camera box sits on the black cat), not focus scoring. The pick rarely lands on the white cat's plane.

Condition b (injected head box), pick / error:
- M3pub: 15/13, 15/4, 12/1, 19/1, 25/10, 29/16; mean error 7.5; spread 17.
- C: mean 3.5, spread 13; C2: mean 4.0, spread 16 (J5-form picks 1, 15, 12, 17, 25 or 28, 17).
- A, B, B2 mostly equal M3pub.
- C+stk(in) and C2+stk(in): S5 17/2, S6 17/4, spread 5, mean 2.2 (stacks in training).

Only about 28 to 30 of 50 frames per cats stack have a library p (the rest are missing and ranked low or dropped).

## Area against mean curve disagreement (AGENT LABELS; area peak / mean peak, more than 2 frames apart)

canon_new stacks 1 to 4: 16/5, 11/5, 12/5, 5/2. cats_box S3 (21/30), S6 (27/30); cats_head S4 (18/13). Pair crops use canon_new stacks 1, 3, 2.

## New-card band changes (bands by merged3 cuts 0.90, 0.70, 0.40; frames with a library p only)

- Condition a (197 scored): B changes 36 (26 up, 10 down), per stack {1: 1, 2: 1, 3: 4, 4: 12, 5: 9, 6: 9}. C2 changes 64 (44 up, 20 down), S4 alone 37.
- Condition b (161 scored): B changes 36 (35 up, 1 down); C2 changes 43 (15 up, 28 down).
- The 10 largest B changes, condition a: S6/28, S1/12, S3/28, S6/32, S5/28, S3/31, S6/9, S6/48, S6/10, S6/47. Sharp black-cat frames (S6/28, S3/28, S5/28) rise from band 0 to 1. Visibly blurred black-cat frames (S6 idx 9, 10, 47, 48) rise to p 0.65 to 0.88 with head label about 0 to 0.35. C2 example: S4/31 goes from 0.062 to 0.823 (head label 0.45).
- Choice made: "best 2 candidates" are B (main form) and C2 (J5 form), the highest ratings AUCs of their forms.

## Timing

- JPEG area features (`j_ms` inside `featpass.py`, `time.perf_counter`): median 7.1 ms over 1764 frames; 25th percentile 4.9 ms, 75th percentile 187 ms, mean 218 ms, maximum 2640 ms. Large zone boxes cost 0.2 to 2.6 s in the pure-numpy Gaussian loop.
- RAW area features (`rawtime.py`, `time.perf_counter`): about 0.86 to 1.3 s per frame on a 5200x5200 box. Only used for agent labels.

## Caveats

- Table fa_p comes from an older library build (correlation 0.61 with the current one); `--src current` is the sensitivity run.
- ORF frames always use the J5 form, so the spider tests only J5 weights.
- Agent labels enter the `+stk` training; those results are in-sample for the stacks.
- The area curve and the RAW area feature measure the same thing (circular); the JPEG area features are a different image but the same kind of quantity, so within-stack AUC on the area curve is partly self-agreement.
- The `<1600` ISO band has a single class.
- The cats card in condition a is mostly a subject-choice test.
- Choices not fixed by the brief: black/white plane tolerance 2 frames; spider pair weight 1, stack frame weight 0.05; label threshold 0.7; bands use merged3 cuts; cats training rows from condition b.

## Rerun

Every script takes its paths on the command line (see each header). Order used, with `<scratch>` the scratch folder and the main venv python with `MAGPIE_SHARPLIB` set:

1. `featpass.py` over the study table frames, stack frames and cats card (`mklist.py` makes the lists); `headbox_pass.py` for the head-box condition; `stackfeat.py`, `curves.py` for the agent curves.
2. `fitcand.py --src table [--stk]` and `--src current`: ratings LOBO.
3. `evalstacks.py <outdir> --stk`: stack metrics, `frames_p.csv`, `eval.md`.
4. `report.py`: spider and cats tables. `spiderdiag.py`: per-feature contributions. `bands.py --scorers B,C2 --cond a|b`: band changes.
5. `crops.py` modes `crops`, `heat`, `pairs`: images (spider 14 and 25, heat map, disagreement pairs, top-10 band changes).

Bulk results and images are in `<scratch>/flat-detail/` (`res_es/`, `img/`, logs `res_table.log`, `res_current.log`, `res_table_stk.log`).
