# Edge-path saturation: mechanism and a one-shot fix

eagle, 2026-10-25. (Pre-registration section written before the candidate's levels were computed; results below it.)

## Pre-registered acceptance / kill rule (written before computing any candidate level on owner frames)

What I had seen before writing it: the candidate readings' AUCs and their per-grade medians on N, card 1 and card 2 (`a_mech.out`).
I had not seen any candidate's levels on owner frames.

The candidate's constants come from the through-focus stacks only (human-derived geometry), never from owner grades. Its levels are
then compared with the owner's grades.

**KILL** if any of these holds:
1. Owner-sharp, non-motion frames of card 1 + card 2 read Soft or Very soft more often than main does on the same frames, plus 2.
2. N (134 owner-graded near misses): pooled AUC of S below 0.75, or within-burst pair accuracy of S below 75 %.
3. More than 10 % of the N owner-sharp frames read Soft or Very soft.

The diag cases are reported for acceptance only; no constant is set or chosen with them.

## 1. Answer

The edge-path saturation is built into the score. The edge path compares an edge width given as a Gaussian sd (`ew_s`, px) with a
limit given as a disc diameter: `max(D_PIX 0.9, airy disc)`, raised by the noise allowance `BETA Ln`. The excess e is then clipped
at 0. That makes four optimistic steps, and they add up:
1. **Units.** A disc of diameter D has sd D / 4, so comparing sd with D is about 2 octaves lenient.
2. **The limit sits at the median.** `D_PIX` is the *median* in-focus floor of the stacks, so half of all in-focus frames already
   sit at or below it.
3. **The se discount.** `s_eff = ew_s 2^-min(se, 0.5)` turns block heterogeneity into a credit of up to x0.71.
4. **The estimator floor.** `ew_s` is pinned at 0.40 px on 25 % of the N owner-sharp frames.

On N (f/7.1-14, ISO 3200-12800) the Airy disc of 2.4 px widens the gap further. Result: S = 100 on 93 % of N owner-sharp, 88 % of
owner-slight and 4 of 4 owner-soft frames. Pooled AUC of S is 0.546 and within-burst pair accuracy 52 %.

The score has no resolution below the limit by design (`max(0, e)`); with the limit at the median in-focus floor, near misses tie
at 100.

**No one-shot fix passes the pre-registered rule.** The best one-shot reading is the Band Ratio (BR = tdm - tdf):
- It is the most consistent with the owner across sets.
- Its constants were set from the stacks alone. As a level it removes 6 of the 7 card-2 owner-sharp frames that main reads Soft,
  and it moves 0805 from Sharp to Probably sharp.
- It **fails** the N criterion: AUC 0.61, pairs 61 %. That kills it.
- Lowering its limit afterwards (post hoc) restores N (pairs 78.5 %) but reads the owner-sharp diag eyes 1145 / 1262 / 1343 / 2193
  Soft. That kills it by the eye rule.

The conflict is in the data, not in the edge path:
- The owner-sharp diag eyes have BR 1.16-1.28.
- That is above the N owner-slight median (1.06) and around the owner-soft 0805 (1.22).
- After the derived diffraction correction, N owner-slight sits at about 0.96.

**Recommendation.** Do not ship a new level yet. Show the owner the cross-set comparison of section 6 to decide where the eyes
stand. Keep the in-burst rank on the one-frame stage-B u_fb (sparrow's 84.8 %, one-shot).

## 2. Data and labels

All readings were measured from the RAWs earlier with runtime code at GATE_V g21 (Box Shrink k 1); main's level is recomputed with
`field.merged` at main (`burst_explain` on one frame).

| set | frames | content | labels |
|---|---|---|---|
| N | 134 (10 bursts) | sharp 96, slight 34, soft 4; f/7.1-14, ISO 3200-12800 | owner grades, human |
| card 1 | 23 | eye-box portraits, non-motion; f/2.8 | owner grades, human |
| card 2 | 28 | non-motion graded picks; f/2.8 | owner grades, human |
| diag | 50 | owner verdicts | acceptance only, never used to choose |
| stacks | 59 (823 crops) | through-focus, f/5.6 | u_geo, human-derived geometry; the only source of constants |

Scripts in `<magpie-data>/eagle-edgesat/`: a_mech, b_br, c_fit, d_combo, e_dbg, f_brsys. Outputs: *.out, a_mech.json, b_br_q*.json.

## 3. Mechanism, per set (edge-path frames; `a_mech.out`)

| set / owner grade | n | S = 100 | ew_s median | at 0.40 floor | se median | s_eff <= 0.9 | u_lim median |
|---|---|---|---|---|---|---|---|
| N sharp | 96 | 93 % | 1.08 | 25 % | 0.11 | 47 % | 1.27 (2.4 px) |
| N slight | 34 | 88 % | 1.28 | 3 % | 0.11 | 21 % | 1.29 |
| N soft | 4 | 4 / 4 | 2.05 | 0 | 0.03 | 0 | 1.29 |
| card 1 sharp | 17 | 71 % | 0.84 | 29 % | 0.28 | 59 % | -0.07 |
| card 1 slight | 6 | 50 % | 1.65 | 33 % | 0.35 | 50 % | -0.08 |
| card 2 sharp | 18 | 17 % | 0.92 | 22 % | 0.37 | 83 % | -0.17 |
| card 2 slight | 4 | 0 | 1.26 | 0 | 0.39 | 50 % | -0.18 |

Answers to the brief:
- **Clamp + u_lim.** Yes, this is the main mechanism. On N, ew_s up to 2.05 px sd stays under the 2.4 px Airy disc. In consistent
  units (disc = 4 sd) N's owner-sharp median would be D 4.3 px, so there is no headroom at all.
- **Best-edge optimism.** ew_s separates owner grades only weakly: N AUC 0.725, owner-sharp vs slight medians 1.08 vs 1.28 sd
  (0.25 octave) against a per-frame scatter of about 1.3 octaves (KB 5bf). Removing the se credit and censoring the floor does not
  restore N (AUC 0.50 and 0.49), because the saturation sits in the limit comparison.
- **0805.** ew_s 1.37 sd, se 0.49 (x0.71 credit -> s_eff 0.98), no edge tile (fa_tiles 0, fa_tile75 0.15), ISO 6400 (BETA Ln
  about 0.23 octave of allowance). The clamp and the allowance give S 98.6. Without the se credit it is 70.4, Probably sharp; the
  owner says Soft.
- **se credit.** Removing it is clean physics, but it fails Case 8: 0031 drops from 77.4 to 66.9. 0348 drops from 87 to 74 and
  1343 from 100 to 81.

## 4. Candidate readings (larger = blurrier; `a_mech.out`)

| reading | N AUC [burst CI] | N within-burst pairs | card 1 AUC | card 2 AUC |
|---|---|---|---|---|
| main S (u_one) | 0.546 [0.43, 0.65] | 52.2 % | 0.588 | 0.469 |
| log2 ew_s (no se, no clamp) | 0.725 | 79.6 % | 0.598 | 0.750 |
| u_fb (stage-B, one frame) | 0.811 [0.73, 0.90] | 84.8 % | 0.647 | 0.635 |
| fa_tile75 | 0.853 [0.75, 0.93] | 85.2 % | 0.529 | 0.625 |
| raw_cut | 0.742 (cover 0.88) | 79.0 % | 0.367 | 0.857 |
| x_E | 0.723 | 78.7 % | 0.662 | 0.737 |
| **Band Ratio (tdm - tdf)** | 0.831 [0.73, 0.95] | 83.3 % | **0.765** | **0.750** |
| tdf | 0.728 | 84.1 % | 0.559 | 0.646 |

Band Ratio is the only reading that ranks well in all three sets, and its level is consistent across them. Medians by owner grade:

| grade | N | card 1 | card 2 |
|---|---|---|---|
| sharp | 0.93 | 0.82 | 0.90 |
| slight | 1.06 | 1.11 | 1.12 |
| soft | 1.49 (N only) | - | - |

fa_tile75 and u_fb carry a set offset: N owner-sharp fa_tile75 0.28 vs cards 0.18, u_fb 1.17 vs 1.67. That is the content floor of
eye boxes (KB 5bm).

## 5. Fix attempts (constants from the stacks only)

Levels are cap-free (no smear cap), compared with main cap-free. Kill rule from the top of this note.

| arm | N AUC(S) / pairs | N sharp read soft | card 1 + 2 owner-sharp read soft | verdict |
|---|---|---|---|---|
| main (cap-free) | 0.503 / 50.5 % | 0 | 2 + 7 | - |
| fix 1: no se credit | 0.503 / 50.8 % | 0 | 2 + 7 | no N gain; fails Case 8 (0031 66.9) |
| fix 1 + 2: floor censored to u_fb | 0.493 / 49.6 % | 0 | 3 + 7 | worse; reads 0491 / 0608 / 0609 / 0010 at 30-54 |
| fix 1 + 2 AND Band Ratio | 0.588 / 60.3 % | 0 | 3 + 7 | killed (rule 2) |
| **Band Ratio level, limit at the stacks' median in-focus BR (pre-registered)** | 0.614 / 61.4 % | 0 | **2 + 1** | **killed (rule 2)**; best on cards (card 2 exact 22 / 28 vs main 16); diag 0805 59.5, 1145 62.5, 1262 63.2, 1343 50.3 |
| Band Ratio, limit at q25 (post hoc) | 0.660 / 67.4 % | 0 | 2 + 4 | killed (rule 2) |
| Band Ratio, limit at q10 (post hoc) | 0.721 / 78.5 % | 0 | 3 + 7 | killed (rules 1, 2); diag owner-sharp 1145 / 1262 / 2193 / 1343 at 24-44 |

Stack calibration: BR_0 = 1.094 (73 in-focus crops, D < 2 px), kappa = 0.293 log10 per octave (43 stacks, IQR 0.15-0.49).

**Cross-set owner-calibrated logistic** (sharp vs not, trained on two sets, tested on the third; `c_fit.out`):
- Rank transfers: BR alone held-out AUC N 0.831, card 1 0.765, card 2 0.750; N leave-one-burst-out 0.816 / pairs 83.3 %.
- The threshold does not transfer. Trained on the cards, it calls all 38 N not-sharp frames sharp.
- Adding u_fb, ew_s or fa_tile75 makes the cross-set transfer worse.

## 6. Physics of the Band Ratio, and the remaining conflict (derived, `f_brsys.py`, proto `2026-10-25-band-ratio-level.py`)

**Derived.** BR = log10(P_mid / P_fine) + 0.255. The system part follows pixel box x OLPF x diffraction.
- Diffraction shift against f/5.6: f/2.8 -0.037, f/10 +0.063, f/14 +0.125 (alpha 2.4; alpha 3.5 within 0.015).
- Extra blur (disc D, equal variance): +0.07 at 2 px, +0.14 at 3 px, +0.23 at 4 px, +0.45 at 6 px.
- So the owner's sharp / slight step of about 0.13-0.2 in BR corresponds to D of about 2.5-3.5 px, matching the owner's 3 px line
  (P_PX).
- The scene exponent alpha moves the floor by 0.46 between 2.4 and 3.5, but the owner-sharp medians agree within 0.1 across the
  three sets, so the effective content floor of these targets is similar.
- The prototype inverts the model (round trip D -> BR -> D_eq exact).

**Diffraction-corrected owner medians** (f/5.6 equivalent):

| set | sharp | slight |
|---|---|---|
| N | 0.87 | 1.00 |
| card 1 | 0.86 | 1.15 |
| card 2 | 0.94 | 1.15 |

- **Sharp agrees across sets, so one floor works.** The owner's slight boundary is about 0.15 lower (stricter) on N than on the
  cards.
- The diag owner-sharp eyes 1145 / 1262 / 1343 / 2193 have BR 1.16-1.28 (about 1.20-1.32 at f/5.6), which is *above* the cards'
  owner-slight median. Owner-soft 0805 sits at 1.22.
- No one-shot reading tested here puts those four eyes at Sharp, 0805 at Soft and the N near misses in order with one set of
  constants. KB 5bj: Line Width separates 0805 (2.39) from the eyes (1.05-1.39), but it failed on the stacks and pairs (5bl).

## 7. Recommendation and next step

1. Do not change the shipped level yet. Every one-shot arm here fails the pre-registered rule.
2. Owner decision with a sheet: the four diag owner-sharp eyes (BR about 1.2-1.3) side by side with N owner-slight near misses
   (BR about 1.0) and card owner-slight eyes (about 1.15). Either the eyes are a content exception (thin lashes on low-contrast
   skin; the Band Ratio reads skin), or the diag verdicts sit at a more lenient standard than the N and card grades.
3. If the owner keeps the eyes Sharp, the level needs a content term that is not a credit. Candidates: Verified Line Width as an
   upper bound on blur where verified thin lines exist (5bm), tested against all three owner sets plus diag. If the owner relaxes
   them, ship the Band Ratio level with its constant set on the owner grades, held out by set, using the derived diffraction and
   blur curves.
4. Independently: in-burst order from u_fb (one-shot, 84.8 % on N) is ready (sparrow A1 / A2), and it fixes the 1262 > 1261 order.
