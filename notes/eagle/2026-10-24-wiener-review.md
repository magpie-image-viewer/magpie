# Box Shrink (Wiener) at high ISO: review of e61adc4 with measurements (eagle, 2026-10-24)

Labels: u_geo on the H + C focus stacks is **human-derived** (owner pair picks -> focus geometry); N near-miss grades are
**human**; pair picks (H, C, P) are **human**; the diag verdicts (CASES.txt) are **human** (owner). No agent labels are used.
Everything below is recomputed from the RAWs at HEAD 950c1ad (detached worktree `magpie-data/eagle-wiener/wt`).
Scripts and outputs: `magpie-data/eagle-wiener/` (`arms.py`, `sheet.py`, `collect.py`, `analyze.py`, `tiles0.py`,
`diag_score.py`, `runval.sh`; `arms.json`, `analyze.out`, `val_*/validate.md`). Synthetic check:
`notes/eagle/proto/2026-10-24-wiener-line.py`.

## 1. Verdict for the owner (plain words)

1. **What blurred the eyelashes in the Library View is not the scoring denoise.** The Library View's "RAW" picture is the
   *pruned* decode: the finest wavelet level of the RAW thrown away entirely (`field/libview.py:635-641` calls
   `rawcrop.box_grey(raw, R)` with no shrink plan, although its docstring says it is "the one the RAW Box scores"). That
   picture loses the lashes at every ISO. Gemini's k change never touched it. Fix: show the scored grey (k 1) there; a
   display change, no model change.
2. **At k 1 (the pre-Gemini strength) the lashes are there.** On R52_0491 (ISO 5000, C-RAW) the k 1 grey shows the same
   lash lines as the unshrunk decode (k 0), with less grain; lowering k only adds grain (contact sheets below).
3. **Gemini's lower k does not recover detail; it adds noise, and the readings lose information.** On the focus stacks at
   ISO 6400 and above, less shrink raises the box readings of defocused frames more than of in-focus ones (a noise credit),
   halves the frames that keep an edge tile, and drops the in-focus vs defocused AUC of edge steepness by 0.12 (CI excludes
   0). On the owner's near-miss grades the sharpest-tile reading falls from 0.863 to 0.728 AUC. On the owner's pair picks
   (1478, recomputed) reverting to k 1 gains +0.2 points by rank (9 flips, +6 / -3) and +1.0 by S (scene CI +0.0..+2.1). It even turns sharp frames
   soft: R52_0518 (hair, owner burst) box p 0.997 at k 1, 0.116 at Gemini's k; five frames of burst 0517-0524 lose every edge
   tile (the "no edge tile" path caps them at *likely*).
4. **Recommendation: revert to k 1 at every ISO** (`SHRINK_K` as before e61adc4, no sn_ref law). Do not ramp k down. Ramping
   it up (the owner's question of 2026-10-22) is not a clear win either: k 2 helps edge steepness at >= 6400 (+0.04 AUC) and
   hurts the sharpest-tile reading on the same frames (-0.03); see section 5. The information that a lower k seemed to
   offer is better taken from the noise-unbiased green-pair readings (Detail SNR tdf / tdm), which do not go through the
   shrink and beat every box reading at >= 6400.
5. **Physics:** per Wiener coefficient, a 1-px line at contrast/noise 2 keeps about 20-30 % of its finest-level energy at
   k 1 and about 50-60 % at k 0.5, but k 0.5 lets through 4.3x more noise energy (synthetic). No one-frame shrink adds
   information; k only moves the bias/noise trade-off, and the library readings (noise-relative tile tests, steepness of
   the grey) were fitted on k 1.

## 2. What the shrink is and where it goes (code, checked)

- Filter (`crxfast/src/shrink.cpp`, `crxfast_shrink_hf`): one level of the CRX LeGall 5/3 lifting wavelet on each Bayer
  plane (half-res, one colour; G1 and G2 separately). Each HL / LH / HH coefficient d is scaled by
  g = clip(1 - k v gain2 / E, 0, 1), v = a max(LL - black, 0) + read_var (the frame's Frame Noise slope a, the plane's
  Dark Strip read variance), gain2 = 1.078 (HL, LH) or 2.25 (HH), E = 3 x 3 mean of d^2. An empirical (power-subtraction)
  Wiener gain: k = 1 is its unbiased form, k = 0 the unshrunk full decode, k -> infinity the pruned decode. The finest
  plane level is 0.125-0.25 cy per sensor px.
- k: `rawgate.shrink_plan` (`field/rawgate.py:314-342`): `rawcrop.BOX_SHRINK` (1 = `SHRINK_K`, env `MAGPIE_RAW_BOX_SHRINK`);
  since e61adc4 k = max(0.35, min(1, 1.70 / sn_ref)) above sn_ref 1.70 when BOX_SHRINK is the default.
- Output: only the RAW Box grey (`rawcrop.box_grey` -> `rawgate.box_features` -> sharplib `measure_u8`): rb_* columns, so
  `fa_p` (box-only contrast p, `cppmodel.raw_level`), `fa_tile75` (es_q75, diffraction-corrected), `es_n50`, rb_sn,
  rb_tiles (the "no edge tile" state). Above sn_ref 1.70 those three are the Fusion inputs; below it the JPEG box is.
- Not touched (they read the unshrunk mosaic `win`, `field/rawgate.py:474-553`): RAW Edge Width (ew_s, x_E), Detail SNR
  (tdf, tdm via `raw_td`), Spectral Cutoff (raw_cut), lum_*; box_mb / Blur Meter read the JPEG grey (`field/track.py`).
- Pictures: Library View "RAW" = pruned decode (k infinity), as above; the denoised panel = sharplib cross-channel Wiener
  (`field/denoise.py`, display only); the Box Edges heat map (`field/libheat.py:100`) calls `shrink_plan` without `full`,
  so it always draws k 1 even where the score used Gemini's k (an inconsistency, moot after a revert).
- Data format: H stacks are lossless RAW; C stacks, N and the diag frames (R52_0491, 0517-0524) are C-RAW
  (exiftool Quality), whose finest level was already dead-zone quantised in camera (KB 5g).

## 3. R52_0491 and burst 0517-0524 (owner verdicts: 0491 "definitively sharp"; 0522 focused, "kinda soft")

Contact sheets (3 x 3: JPEG, pruned = Library View RAW, k 2, k 1, Gemini k, 0.5, 0.35, 0, Oriented Wiener; box readings
printed on each tile): `magpie-data/eagle-wiener/sheet-R52_0491.png`, `sheet-R52_0491-sub.png` (4x zoom on the lash
strip), `sheet-R52_05{17..24}.png`. Looked at: the pruned tile has no lash lines; k 2 faint; k 1, k 0.5, k 0.35, k 0 show
the same lash lines with grain rising; the JPEG is crisper (Canon sharpening). R52_0518 (hair): same picture.

Box readings per arm (sn_ref 3.4-3.95, Gemini k 0.43-0.50):

| frame | fa_tile75 k2 / k1 / gem / k0 | es_n50 k1 / gem | fa_p k1 / gem | edge tiles k1 / gem |
|---|---|---|---|---|
| R52_0491 | 0.153 / 0.180 / 0.219 / none | 0.154 / 0.166 | 0.003 / 0.007 | 22 / 14 |
| R52_0517 | 0.176 / 0.197 / 0.219 / 0.230 | 0.147 / 0.161 | 0.271 / 0.210 | 35 / 29 |
| R52_0518 | 0.299 / 0.394 / 0.462 / 0.546 | 0.300 / 0.338 | **0.997 / 0.116** | 23 / 24 |
| R52_0520 | 0.174 / 0.192 / none / none | 0.155 / 0.170 | 0.103 / 0.058 | 11 / 0 |
| R52_0522 | 0.142 / 0.190 / none / none | 0.191 / 0.203 | 0.001 / 0.000 | 12 / 0 |
| R52_0524 | 0.144 / 0.160 / none / none | 0.133 / 0.147 | 0.045 / 0.037 | 22 / 0 |

One-frame Fusion path at HEAD (track.measure, camera AF box): every one of these frames is level *sharp* at gem, k 1 and
k 2 (merged25's S reads ew_s, pinned at 0.4 px here, not the box). The ranking p_blur3 moves with k for every frame in the
same direction (0491 0.445 -> 0.622 at gem; 0517 0.799 -> 0.838; 0520 0.368 -> 0.434; 0522 0.407 -> 0.482; 0524 0.716 ->
0.816; all lower at k 2): a uniform lift, the signature of a credit. 0491's box p is near 0 in every arm including k 0, so
the shrink was never what made it read soft.

## 4. Focus stacks (u_geo human-derived) and N grades (human)

Same frames and boxes as the level study (5bf): 59 stacks, 823 frames (in-focus D < 2 px: 73 frames in 40 stacks; at
>= 6400: 28 stacks, 632 frames, 20 in focus in 12 stacks). AUC in-focus vs D > 3 px pooled, stack-bootstrap CI;
dAUC vs k 1 paired on frames both arms read. Full table: `magpie-data/eagle-wiener/analyze.out`.

ISO >= 6400 (H, lossless; where Gemini's k acts):

| reading | arm | coverage | AUC [CI] | dAUC vs k1 [CI] | within-stack rho | dIn / dOut vs k1 |
|---|---|---|---|---|---|---|
| fa_tile75 | k2 | 489/632 | 0.700 [0.535, 0.847] | -0.032 [-0.074, -0.003] | +0.35 | -0.030 / -0.020 |
| fa_tile75 | k1 | 298/632 | 0.883 [0.777, 0.946] | | +0.67 | |
| fa_tile75 | gem | 136/632 | 0.851 [0.697, 0.942] | -0.029 [-0.091, +0.018] | +0.72 | +0.037 / +0.043 |
| fa_tile75 | k0 | 77/632 | 0.816 [0.583, 0.940] | -0.071 [-0.282, +0.058] | +0.62 | +0.047 / +0.063 |
| es_n50 | k2 | 558/632 | 0.768 [0.624, 0.891] | +0.043 [+0.020, +0.065] | +0.63 | -0.016 / -0.021 |
| es_n50 | k1 | 558/632 | 0.725 [0.576, 0.856] | | +0.57 | |
| es_n50 | gem | 561/632 | 0.599 [0.449, 0.740] | -0.123 [-0.202, -0.051] | +0.22 | +0.046 / +0.070 |
| es_n50 | k0 | 568/632 | 0.539 [0.383, 0.678] | -0.183 [-0.315, -0.082] | -0.38 | +0.096 / +0.142 |
| fa_p | k2 | 558/632 | 0.661 [0.405, 0.901] | +0.027 [-0.007, +0.072] | +0.27 | |
| fa_p | k1 | 548/632 | 0.640 [0.405, 0.880] | | +0.33 | |
| fa_p | gem | 551/632 | 0.672 [0.522, 0.837] | +0.030 [-0.102, +0.183] | +0.38 | -0.030 / +0.043 |
| tdf (no shrink) | - | 632/632 | 0.859 [0.783, 0.958] | | +0.75 | |
| tdm (no shrink) | - | 632/632 | 0.836 [0.757, 0.936] | | +0.91 | |

All ISO (59 stacks): fa_tile75 gem -0.066 [-0.113, -0.030], coverage 327 vs 489 of 823; es_n50 gem -0.167 [-0.253,
-0.084], k2 +0.055 [+0.027, +0.087]; fa_p gem -0.022 [-0.075, +0.034]. Below 6400 every arm is within +-0.01 of k 1
(Gemini's k is 1 below sn_ref 1.70; 1600-5000 es_n50 gem +0.006 [+0.000, +0.018]).

Credit test: with less shrink both in-focus and defocused readings rise, defocused more (es_n50 at >= 6400: +0.046 vs
+0.070; fa_tile75 +0.037 vs +0.043): noise inflates the steepness of soft frames more. In-focus floor spread across stacks
does not shrink in a way that pays (fa_tile75 sep 1.63 at k 1 and gem, but on 136 instead of 298 frames).

No edge tile (fa_tile75 missing; the "no edge tile" cap at likely): in-focus stack frames at >= 6400: pruned 11, k2 0, k1 5,
gem 9, k0 11 of 20; D > 3 px frames: k2 143, k1 323, gem 478 of 595. N human-sharp at >= 6400: k1 0, gem 2 of 71;
N slight/soft: k1 0, gem 6 of 31.

N (human, 134 frames, 96 sharp, 10 bursts, C-RAW, AF box), sharp vs rest, pooled / within-burst AUC, burst bootstrap:

| reading | k2 | k1 | gem | k0.5 | k0 |
|---|---|---|---|---|---|
| fa_tile75 | 0.765 / 0.828 | **0.863 / 0.855** | 0.728 / 0.791 | 0.774 / 0.821 | 0.689 / 0.854 |
| fa_p | 0.743 / 0.830 | 0.744 / 0.830 | 0.739 / 0.807 | 0.744 / 0.832 | 0.682 / 0.715 |
| es_n50 | 0.708 / 0.818 | 0.698 / 0.800 | 0.680 / 0.807 | 0.706 / 0.807 | 0.549 / 0.823 |

(CIs are wide, e.g. fa_tile75 k1 pooled [0.772, 0.938], gem [0.631, 0.852]; tdf 0.728 / 0.839 for reference.)

## 5. A noise-adaptive alternative

- **Oriented Wiener** (eagle, tested here): E = max over 4 orientations of a 5-tap mean of d^2, k calibrated (1.61) for the
  same white-noise leak as k 1. Idea: the 3 x 3 window dilutes a 1-px line about 3x. Result: equal to k 1 within +-0.005
  AUC on every reading and set (N fa_p within-burst 0.851 vs 0.830, CI overlapping); synthetic: no line kept better than
  k 1 at equal leak. **Killed.**
- **k ramped up with noise** (owner's question): k 2 at >= 6400 helps es_n50 (+0.043 [+0.020, +0.065]) and keeps an edge
  tile on every in-focus stack frame, but hurts fa_tile75 on common frames (-0.032 [-0.074, -0.003]) and N fa_tile75
  (0.765 vs 0.863 pooled), and adds a tile to 180 more defocused frames. Not adoptable without a refit; it is an arm
  for the re-tune, not a default.
- **None + noise-aware readings**: the green-pair Detail SNR (tdf / tdm) reads the unshrunk mosaic noise-unbiased and is
  the best single reading at >= 6400 on the stacks; the content router / Joint Level re-tune
  (`notes/eagle/2026-10-24-protocol-audit.md`) should weight it there rather than push the box readings with a lower k.

Kill rule for any future k law: paired dAUC vs k 1 on the u_geo stacks at >= 6400, for fa_tile75 and es_n50 each, CI
not entirely above 0 -> reject; and coverage of in-focus frames must not fall.

## 6. Pair agreement (H, C, P, human picks), recomputed

`analysis-scripts/pairval/validate.py` at HEAD 950c1ad, scored from the RAWs three times: shipped law (gem), fixed k 1
(`MAGPIE_RAW_BOX_SHRINK=1.0000001`), fixed k 2. Picks: scratch copies in `magpie-data/sparrow-gemini-val/picks`. Reports
`magpie-data/eagle-wiener/val_gem|val_k1|val_k2/validate.md`. Not a refit: the shipped weights at each k.

Ground Truth Fusion Order Stability, ranking by p_blur3 (1478 pairs; top 5 = 348 pairs of the baseline's top 5):

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline: shipped Gemini k law (HEAD) | 1280/1478 (86.60%) | 0 (0.00%) | 308/348 (88.51%) | 0 (0.00%) |
| k 1 (revert) | 1283/1478 (86.81%) | 9 (0.61%) (+6, -3) | 310/348 (89.08%) | 4 (1.15%) (+3, -1) |
| k 2 (vs k 1) | 1284/1478 (86.87%) | 5 (0.34%) (+3, -2) | 311/348 (89.37%) | 1 (0.29%) (+1, -0) |

Ranking by S (ties 0.5): gem 1236/1478 (83.63 %), k 1 1250.5 (84.61 %; 54 flips +41 / -13; top 5 271.5 -> 280.5 of 348, 32
flips +25 / -7), k 2 1242.5 (84.07 %; vs k 1 51 flips +17 / -34). S ties 108 (gem) -> 77 (k 1) -> 97 (k 2).

Per set, k 1 minus gem, paired [burst CI | scene CI]: H (all >= 6400) p_blur3 +0.3 [-0.2, +0.9 | -0.2, +0.7], S +1.3
[-0.3, +3.1 | +0.1, +2.7]; C +0.0 (C-full >= 6400 +2.0 [+0.0, +5.3]); P +0.0; all sets S +1.0 [-0.2, +2.3 | +0.0, +2.1].
Below 6400 every row is +0.0 (the law gives k 1 there). k 2 minus k 1: p_blur3 +0.1 [-0.1, +0.3], S -0.5 [-1.9, +0.6]
(H S -0.8). Reading: the revert is neutral to slightly positive on order (S by the scene CI) and loses nothing; k 2 is
neutral on p_blur3 and slightly negative on S. The pair sets see the box inputs only through the Fusion weights, so they
are a weak lens here; the u_geo and N tables above carry the evidence.

## 7. What is checked, derived, inferred

- Checked numerically: numpy copy of the shrink equals crxfast k 1 (identical readings on R52_0491); every table above;
  synthetic line retention and noise leak (proto). C-RAW status by exiftool.
- Derived: Wiener gain interpretation; line dilution by the 3 x 3 window (the synthetic shows it is not the binding
  limit: at c/sigma 4 the oriented window keeps the same share as the box window at equal leak).
- Inferred: that the owner saw the Library View RAW picture (pruned) when judging the lashes "almost completely blurred"
  (it matches the pictures; the brief's wording).
- Not done: a refit of the Fusion weights at another k (the re-tune job owns it).
