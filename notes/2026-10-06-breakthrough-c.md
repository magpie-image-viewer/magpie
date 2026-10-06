# Breakthrough push C: read-ahead anchors, leapfrog steering, chain-box combinations, Fine Recentre, ONNX

Research spike, 2026-10-06, branch `breakthrough-c`. Code: `analysis-scripts/track/bt_c_dino.py`,
`bt_c_eval.py`, `bt_c_report.py`, `bt_c_onnx.py` (all throwaway, not imported by the runtime). Bulk output under
`<scratch>/breakthrough/c/`. Nothing in the runtime changed; no version constant bumped.

All truth is the user's own point labels (snapshot `points.snapshot.csv`, byte-identical to round 3's). No agent
labels are used anywhere.

## The ideas tested

The user's ideas, quoted:

1. "Would a readahead concept help here? Run the initial seed check on all the frames ahead, see which one matches
   the best - anchor to that + the second frame, see if they agree in the middle. We could bridge gaps like that
   effectively too I think, find the motion between the anchors, bridge and average it."
2. "Can H3 be used to build rough subject movement tracks so we can steer the finding of the next anchor?"

Families (every grid fixed in `bt_c_eval.py` / `bt_c_dino.py` and committed in 558ccc0 before any of its results were
seen):

- **RA, Read-ahead Anchors (idea 1), 24 configs.** Every frame gets a quality q = SM similarity + margin over the best
  SM peak farther than 1.5 % of the width (frames with a real match, similarity at least 0.5). Anchors are added
  greedily into the longest gap at its best-q frame until every gap is at most G frames. Optional chain filter (cf1):
  the SM point must lie inside agent A's chain box widened by 0.25 of its longer side, where the chain has a
  detection. Between two anchors H3 runs forward from the left and backward from the right, blended by distance. If
  the two carries disagree in the middle third (median distance above A % of the width), the less supported anchor
  of the pair is dropped (support = agreement with its other neighbour, then q; the seed is never dropped; at most
  10 drops) and the gap is filled again. Frames where the carries still disagree take the plain SM point. Fill c =
  carry blend; ci = blend averaged with the pan-cancelled linear interpolation of the two anchors ("find the motion
  between the anchors, bridge and average it"). Grid: G {5, 10, 20} x A {1.5, 3} x cf {0, 1} x fill {c, ci}.
- **LF, Leapfrog Steering (idea 2), 20 configs.** From the last anchor a, the next anchor is the best candidate
  among the SM peaks (up to 4 per frame; non-top peaks NCC-refined with the seed template, R32) of the next G frames.
  Score = similarity - lam x max(0, d / rho - 1), d = distance to the prior path, rho = 1.0 % + 0.25 % per frame since
  the anchor + the H3 vs M2_r4 disagreement (% width). Soft penalty, never a hard reject. Priors: none (lam 0), h3
  (H3 carried from the anchor), ch3 (the H3 prior clipped into the widened chain box on detection frames). The
  agreement check tries the top 3 frames; if none agrees, the best is taken anyway. Bridging as RA (fill c). Grid:
  none x G {5, 10} x A {1.5, 3}; h3, ch3 x G {5, 10} x lam {0.05, 0.15} x A {1.5, 3}.
- **CB, Chain Box combinations, 5 configs.** CBs lam {0.02, 0.1}: per frame the SM peak maximising similarity -
  lam x distance outside the widened chain box. CBx tol {0, 0.25}: B's XFeat point replaced by A's DH point when
  outside the chain box (widened by tol). CBd: SM point; outside the box, the best peak inside, else the DH point.
- **AA_SM, 12 configs.** Agent B's pre-registered Auto Anchors grid with the two DINO sources (B's code
  `bt_b_anchor.py`, never run by B).
- **SMg, 9 configs.** Agent B's pre-registered 9-config Semantic Seed Match grid, completed here (6 configs B never
  ran plus B's 3).
- **SMF, Fine Recentre (own idea), 4 configs.** Targets SM's 1-2 % within-part offset (55 px patches at S2048): the
  SM_S2048 point is re-located by a second DINOv2 crop of side S2 {512, 1024} full px around it, template block T
  {1, 3} at the click in a crop of the same side in the seed frame, argmax within 2 % of the width. Declared before
  any round C result. Ranked first of my own ideas because the strips of rounds A / B show the remaining misses are
  mostly near-misses on the right subject; a second idea (sky-bird specific margin gating) was not run.
- **ORA_RA, ORA_LF (diagnostic).** The same anchor frames with the truth point where the frame has a visible user
  label.

Configs: 24 + 20 + 5 + 12 + 9 + 4 = 74 scored configs, all pre-registered; 0 post hoc. Each family is under 40.

## Protocol

Identical to agents A and B, scored with `bt_b_eval.py`: one click at the first visible user label of each target,
never reseeded; 19 targets, 8 bursts, 777 visible rows, 95 occluded rows, 19 occlusion episodes. hit@1 / hit@3 =
error below 1 % / 3 % of the width; box tolerance; median error; first-loss survival (median visible frames), never
lost (% of targets), recovery within 5 frames after an occlusion. Paired differences against H3, against B's
SM_S2048_T3_R32_g1 ("SM") and against A's DH_DC_s8_p1_dax_R16_c0 ("DH"): burst bootstrap, 2000 draws, 95 % CI,
per-burst signs (+ / - / =). LOBO pick on pooled hit@3 (ties hit@1, then median) beside the in-sample pick.

## Results (visible rows)

Baselines: H3 40.3 / 56.8 [35.7, 75.7] / 1.46; SM 58.4 / 86.7 [78.4, 95.8] / 0.75; DH 39.8 / 75.0 [61.2, 88.0] /
1.40; XF 56.6 / 74.1 [60.7, 88.2] / 0.77.

Format: hit@1 / hit@3 [CI] / median % | d hit@3 [CI] signs; d hit@1 [CI] vs H3, vs SM, vs DH | survival / never
lost / recovery.

- LF[L]: 62.7 / 91.5 [87.1, 96.3] / 0.70 | H3 +34.7 [+16.8, +56.7] 6+/1-/1=; +22.4 [+6.4, +38.4] | SM +4.8
  [-4.7, +14.3] 3+/3-/2=; +4.2 [-1.8, +11.2] | DH +16.5 [+5.2, +30.7] 6+/1-/1=; +22.9 [-0.3, +40.8] | 35 / 68.4 /
  94.7
- LF[i] (LF_ch3_G10_l0.05_A3): 64.2 / 94.0 [91.7, 96.9] / 0.69 | SM +7.2 [+0.0, +14.5] 3+/2-/3=; +5.8 [-0.1, +11.9]
  | DH +18.9 [+5.6, +34.8] | 35 / 68.4 / 94.7
- RA[L]: 55.3 / 80.1 [72.1, 90.8] / 0.79 | SM -6.7 [-16.8, +1.0] 3+/4-/1=; -3.1 [-11.0, +3.9] | DH +5.0 [-9.4,
  +22.8] | 30 / 52.6 / 68.4
- RA[i] (RA_G10_A1.5_cf0_c): 62.5 / 87.5 [80.4, 95.3] / 0.70 | SM +0.8 [-3.0, +4.3] 4+/2-/2=; +4.1 [-1.2, +8.6] |
  30 / 63.2 / 100
- CB[L]: 57.3 / 85.1 [77.0, 95.1] / 0.78 | SM -1.7 [-12.6, +8.0] 2+/1-/5=; -1.2 [-9.4, +7.3] | 30 / 57.9 / 78.9
- CB[i] (CBs_l0.1): 62.5 / 91.2 [85.9, 96.8] / 0.70 | SM +4.5 [-0.8, +12.3] 2+/1-/5=; +4.1 [+0.0, +12.3] | 32 /
  63.2 / 100
- AA_SM[L]: 53.2 / 79.8 [68.0, 88.4] / 0.94 | SM -6.9 [-21.1, +2.5]; -5.3 [-17.7, +3.8] | 15 / 31.6 / 94.7
- AA_SM[i] (AA_SM_S2048_T3_R32_g1_t0.55_n5): 54.1 / 82.2 [74.9, 88.9] / 0.93 | SM -4.5 [-14.2, +2.7]
- SMg[L]: 64.0 / 86.0 [76.4, 96.3] / 0.69 | SM -0.8 [-2.5, +0.9] 1+/3-/4=; +5.5 [-1.0, +12.0] | 30 / 57.9 / 100
- SMg[i] (SM_S2048_T3_R0_g1): 64.9 / 87.3 [78.2, 97.1] / 0.70 | SM +0.5 [-1.3, +3.0]; +6.4 [+0.0, +12.6]
- SMF[L]: 65.3 / 88.3 [79.7, 97.4] / 0.52 | SM +1.5 [-0.2, +3.5] 3+/1-/4=; +6.8 [+1.7, +11.6] | 32 / 63.2 / 100
- SMF[i] (SMF_S1024_T1): 64.6 / 88.4 [79.8, 97.5] / 0.52 | SM +1.7 [-0.1, +3.8]; +6.2 [+0.9, +11.4]
- ORA_RA[L]: 88.7 / 96.7 [94.0, 99.3] / 0.06; ORA_LF[L]: 91.9 / 98.7 [97.5, 99.7] / 0.03 (diagnostic, see warnings)

Per-burst hit@3 (crow-ground, crow-sky, reeds, sky-birds, soccer, tern, tit, wagtail):

- SM: 85.7, 100, 72.2, 67.6, 93.9, 100, 100, 92.6
- LF[L]: 92.3, 100, 89.4, 94.1, 81.1, 98.5, 100, 90.1
- RA[L]: 90.1, 97.4, 72.8, 69.6, 63.5, 92.5, 100, 84.0
- CB[L]: 85.7, 100, 78.8, 85.3, 66.2, 100, 100, 92.6
- SMF[L]: 92.3, 100, 74.8, 65.7, 93.9, 100, 100, 97.5
- SMg[L]: 85.7, 100, 70.9, 61.8, 93.9, 98.5, 100, 96.3
- AA_SM[L]: 87.9, 88.2, 76.8, 76.5, 89.9, 77.6, 100, 40.7

LF's LOBO loss on soccer (81.1 against 93.9 in-sample) comes from the held-out pick LF_ch3_G10_l0.15_A3.

Anchors of the in-sample picks (per target excluding the seed / anchors on visible labels / within 1 % / within 3 %):

- RA_G10_A1.5_cf0_c: 12.1 / 190 / 68.4 / 93.2
- LF_ch3_G10_l0.05_A3: 15.1 / 244 / 65.2 / 93.4
- AA_SM_S2048_T3_R32_g1_t0.55_n5: 7.7 / 123 / 60.2 / 88.6

The chain filter (cf1) raises RA anchor precision at 3 % from 88.6-95.4 to 95.0-97.5 but lowers hit@3 by 0.9-3.0
points in every pair. The steered LF configs have higher anchor precision at 3 % than unsteered LF (none 84.7-86.4;
h3 / ch3 G10 lam 0.05 93.3-93.4). Every config with its anchor stats is listed in `<scratch>/breakthrough/c/report_c.txt`.

Kill rule: LF (both picks), RA in-sample, CB in-sample, SMF (both picks) and SMg (both picks, hit@1) have a
positive point estimate against SM on hit@3 or hit@1, so the rule does not trigger. RA[L], CB[L] and AA_SM (both
picks) are negative on both. Against SM, CIs above zero: SMF[L] hit@1 +6.8 [+1.7, +11.6], SMF[i] hit@1 +6.2 [+0.9,
+11.4]; CIs with lower edge at +0.0: LF[i] hit@3 +7.2 [+0.0, +14.5], SMg[i] hit@1, CB[i] hit@1. LF[L] (the LOBO
number) crosses zero: +4.8 [-4.7, +14.3].

## Strips

`<scratch>/breakthrough/c/strips/` (every 3rd frame; green circle user label, blue H3, red SM, orange
LF_ch3_G10_l0.05_A3, yellow frame = an LF anchor on that frame):

- sky-birds t2: H3 drifts off the bird into the sky; LF stays on the body, about 1-2 % off the label.
- crow-ground t1: from f33 on LF sits on the cheek, off the eye.
- soccer t2: the label moves from the ear to the head centre as the head turns; LF and H3 sit at the lower left of
  the head, about 1.5-2 % off.
- wagtail t2: SM sits on the eye; LF sits above the head, in the sky, on f23-f41. LF is worse than SM here.
- tern t2: rendered, not viewed.

## Timings

- Torch DINOv2 ViT-S/14, one 518 x 518 crop (crop + resize + forward), pinned to the 12 allowed cores, load about 9:
  S1024 489 ms, S2048 468 ms at 2 threads; 273 / 494 (min 261) ms at 12 threads. The ViT input is 518 x 518 at both
  sides, so the cost is the same.
- ONNX Runtime 1.30.0 CPU (repo venv), same crops, forward only: 544 ms (min 490) at 2 threads, 293 ms (min 264) at
  12 threads. Not faster than torch on this machine. Tokens: max abs diff 1.63e-4 raw,
  6.3e-6 after L2 normalisation, min cosine 1.000000 over 20 crops. SM_S2048_T3_R32_g1 re-run on tern with ORT
  features: hit@1 / hit@3 82.1 / 100.0, median 0.39, identical to torch on the 67 visible rows; max point difference 0.000 %
  (the coarse global map stays B's torch cache).
- SM grid runs (4 processes x 2 threads, under load): 1252-1406 ms per frame per config; SMF 1024-1102 ms per frame
  on top of SM.
- Cold, one process, OMP 1, on top of the cached SM run, the cached KLT / affine and the cached chain:
  LF_ch3_G10_l0.05_A3 207 ms per frame, RA_G10_A1.5_cf0_c 125 ms, CBs_l0.1 84 ms (`bt_c_eval.py timing`, perf_counter).
- Cached and reused (not recomputed): agent A's `res_chain.pkl`, agent B's `res_dino.pkl`, `res_xfeat.pkl` and the
  per-burst `rgb2.npy` / `coarse.npy`, round 2 / 3 KLT and affine caches.

## Warnings and unverified items

- The oracle replaces the anchor point by the truth label at the same frame, and that frame is also a scored row:
  its error is 0 by construction. ORA numbers are inflated by this (anchors sit on 190 / 777 visible rows for RA and 244 / 777 for LF in the
  in-sample picks, more for G5); treat them only as
  an upper bound on what better anchors could give, not as a measured gap.
- Anchor precision counts only anchors on frames with a visible user label.
- LF and RA select anchors with SM similarity; their gains are bounded by SM's own candidates (no new detector).
- 19 targets in 8 bursts; CIs are wide and LOBO picks vary by burst for RA.
- ORT and torch timings were taken while another agent used 4 other cores (load 8.5-11); torch at 12 threads S2048
  had a slow median (494 ms) with a 261 ms minimum.
- The strips show every 3rd frame; anchors on other frames are not marked.
- Not run: a sky-bird specific idea (gate anchors by margin only on low-texture backgrounds); LF combined with SMF.

## Commits and commands

Commits on `breakthrough-c`: the pre-registration WIP commit (grids declared before any result), the report /
ONNX WIP commit and the results commit with this note.

```sh
cd <scratch>/breakthrough/c
./run.sh torch bt_c_dino.py grid --jobs 4      # B's 6 unrun SM configs -> res_dino6.pkl
./run.sh torch bt_c_dino.py fine --jobs 4      # Fine Recentre -> res_smf.pkl
./run.sh torch bt_c_dino.py timing
./run.sh repo bt_c_eval.py run --jobs 2    # RA, LF, CB, AA_SM, ORA -> res_c.pkl, aux_c.pkl
./run.sh repo bt_c_eval.py report          # -> report_c.txt
./run.sh repo bt_c_eval.py strips --best LF_ch3_G10_l0.05_A3
./run.sh repo bt_c_eval.py timing --best LF_ch3_G10_l0.05_A3,RA_G10_A1.5_cf0_c,CBs_l0.1
./run.sh onnx bt_c_onnx.py export; ./run.sh repo bt_c_onnx.py check; ./run.sh repo bt_c_onnx.py hit
```

`run.sh` pins every job to the 12 allowed cores and sets the venv (torch: agent B's venv read only; onnx: an own
venv that adds onnx and onnxscript; repo: the repository venv).
