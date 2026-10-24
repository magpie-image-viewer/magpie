# Band Ratio level with a Verified Line Width bound (one-shot candidate)

eagle, 2026-10-25. The pre-registration below was written before any level of this candidate was computed.

## Context (owner, human, 2026-10-25)

In a blind sort of plain crops the owner graded all four diag eyes (1145, 1262, 1343, 2193) Sharp, next to card owner-slight eyes
of equal or lower Band Ratio, and 0805 Slight. Owner: the N grades were made in Band Octave / burst views, a stricter standard than
a plain crop.

## Candidate (fixed before computing)

1. **Band Ratio level.** BR = tdm - tdf. The derived forward model (proto `2026-10-25-band-ratio-level.py`) supplies the
   diffraction shift dBR_diff(N) against f/5.6 (pitch from the file, via the runtime's Airy width) and the blur curve dBR_blur(D).
   D_BR = dBR_blur^-1(BR - BR_floor - dBR_diff(N)), extra-blur disc in sensor px. A frame with tdf or tdm at the floor has no BR and
   takes main's stage-B u_fb.
2. **Verified Line Width bound** (5bm; Line Bound of `eagle-eyebox/p_combo.py`). Monotone 90th percentile of stack u_geo (human-
   derived) among stack crops with verified q10 <= q, per noise group (ISO < 6400 / >= 6400), at least 10 crops per point.
   u_VLW = B(q10). A frame with verified thin lines cannot be blurrier than the stacks' q90 at that line width.
3. **Combination:** u = min(log2 hypot(D_lim, D_BR), u_VLW), with D_lim = max(D_PIX, airy). S = 100 2^-max(0, u - u_lim), u_lim =
   log2 D_lim + BETA Ln (noise only sets the limit). No se credit; ew_s is not used. Shipped bands 74 / 45 / 28. Smear caps out of
   scope (non-motion frames only).
4. **The one fitted constant: BR_floor.** Grid 0.60-1.20 in steps of 0.005, maximising exact three-level agreement (sharp / slight
   / soft) on the training set; ties take the middle of the tied range.
   - Direction 1: fit on card 1 + card 2 (non-motion owner grades), test on N; diag is acceptance only.
   - Direction 2: fit on N, test on card 1 + card 2; diag acceptance only.
   - N is also reported with a per-view offset, BR_floor_N = BR_floor_cards + delta, delta fitted on N leave-one-burst-out, shown as
     a label-standard difference (Band Octave / burst views vs plain crops), not hidden.

## Pre-registered kill rule

KILL the candidate if any of these holds:
1. **Cards, direction 2 (held out):** owner-sharp read Soft or Very soft > 3 of the card owner-sharp frames, or within-one-level
   agreement < 90 %.
2. **N, direction 1 (held out, raw, no offset):** pooled AUC of S < 0.75, or within-burst pair accuracy of S < 75 %, or > 10 % of
   N owner-sharp read Soft or Very soft.
3. **Diag acceptance:** any owner-sharp diag frame of the acceptance cases (0055 if present, 0608, 0609, 1343, 1966, 1969, 2191,
   2193, 0031, 0032, and the owner's blind-sort Sharp 1145, 1262) reads Soft or Very soft under either direction's floor.

Reported, not kill criteria: N with the offset, level shares on the card-2 shoot (2623 frames) and the eye-box card (2285), and
VLW cost per box.

## Results (`<magpie-data>/eagle-edgesat/h_brlb.out`, `i_shares.out`)

**Verdict: KILLED on all three pre-registered criteria.**

Fitted floors (f/5.6 equivalent): 1.175 on card 1 + card 2 (train exact 37 / 51) and 0.960 on N (train exact 108 / 134). N's
floor is 0.215 lower, i.e. the owner's N standard is stricter (the label-standard difference the owner described).

| check | candidate | main (cap-free) | rule |
|---|---|---|---|
| N, cards floor (held out) | AUC 0.618, pairs 62.2 %, exact 100 / 134, owner-sharp read soft 0 / 96 | AUC 0.503, pairs 50.5 %, exact 93 | **fail** (AUC < 0.75, pairs < 75 %) |
| N, per-view offset (floor fitted on N leave-one-burst-out) | AUC 0.762, pairs 78.4 %, exact 106 | - | reported only |
| cards, N floor (held out) | exact 25 / 51, within one 67 %, owner-sharp read soft 13 / 41 (card 1 3 / 17, card 2 10 / 24) | exact 31, within one 82 %, 9 / 41 | **fail** |
| diag, either floor | 1343 Soft under the cards floor; 1145, 1262, 1343, 2193 Soft or Very soft under the N floor; 0805 Soft (owner now says Slight) | all four eyes Sharp or Probably sharp | **fail** |

**Why it fails.**
1. **The Verified Line Width bound almost never binds where it matters.** Coverage is N 82 / 134, card 1 20 / 23, card 2 20 / 28,
   diag 43 / 50. The owner-sharp diag eyes have q10 1.14-1.47 px, and the stacks' q90 u_geo at that line width lies above the Soft
   edge. The bound is active only on frames that are already blurry (1146, 1261, 1342, 1344).
2. **The disc-scale level is far stricter than the owner.** On the D_PIX 0.9 reference the shipped bands 74 / 45 / 28 fall at a
   total disc of about 1.2 / 2.0 / 3.2 px. The owner's sharp / slight line is about 3 px (P_PX), and the Band Ratio step between
   owner sharp and slight corresponds to about 3 px of extra blur.
   - With consistent units the Probably-sharp band almost vanishes: card-2 shoot shares are 57 / 5 / 16 / 22 % under the cards
     floor vs main's 49 / 28 / 16 / 7 %.
   - Main hides this because its edge path is about 2 octaves lenient (sd vs disc, note 2026-10-25-edge-saturation).
3. **The label standards disagree** (N floor 0.215 below the cards floor). No single floor serves both.

Level shares (sharp / probably sharp / soft / very soft, %):

| arm | card-2 shoot (2623) | eye-box card (2285) |
|---|---|---|
| main cap-free | 49 / 28 / 16 / 7 | 69 / 22 / 7 / 2 |
| candidate, cards floor | 57 / 5 / 16 / 22 | 71 / 6 / 10 / 13 |
| candidate, N floor | 34 / 5 / 28 / 33 | 45 / 5 / 18 / 32 |

**VLW cost.** numpy prototype: 9.5 s on a 512 x 512 box with dense synthetic lines. The stored real runs took a median 5.4 s per
frame (runtime measure + VLW, window capped at 512 px). Most of it is the per-line-pixel orientation and width search. A C++ port
needs about 100x to fit the runtime (target < 50 ms per box); sharplib has no line-width kernel today (inferred from the earlier
eye-box work; not re-checked).

## What this means for the next step (inference)

- Any unit-consistent one-shot level must also move the level scale. Either the bands or the limit reference must sit at the
  owner's line (P_PX 3 px as the sharp / slight edge), not at D_PIX 0.9 x 1.35.
  - A Band Ratio level whose Sharp edge is placed at D_tot = 3 px on the derived curve would put the owner-slight card eyes
    (Band Ratio about 1.15) near the edge and the four diag eyes (1.16-1.28) just past it. It still conflicts with them unless the
    eyes are treated as a content exception.
- The eyes are owner-sharp at Band Ratio 1.16-1.28 next to owner-slight eyes at 1.09-1.19 (blind sort). With these labels Band
  Ratio cannot separate them, and neither can any reading tested so far (u_fb, fa_tile75, ew_s, VLW q10). The owner's own caveat
  (small low-resolution crops) means these grades are noisier than burst-view grades.
- Proposal: keep main's level for now. Ship the u_fb in-burst order (one-shot, 84.8 % on N). Collect owner grades on full-
  resolution eye frames shown in the owner's normal view, which the N standard says is stricter. Then refit one constant on those.
