# One-shot numeric score: an unsaturated u (log2 px) that orders frames everywhere

eagle, 2026-10-25. Owner: "focus on the numerical rating, we can set the sharpness thresholds later". This note covers the number
only; the level bands are set later. The pre-registration below was written before any arm was scored.

## Arms (one-shot; u = log2 of a blur-disc diameter in sensor px, larger = blurrier)

- **A0 main:** merged26 one-frame u_one (edge path: log2 max(D_PIX, airy, ew_s 2^-min(se, 0.5)); fallback u_fb). Reference.
- **A1 edge, unit-fixed:** u = log2(4 ew_s). 4 sd = the diameter of the uniform disc with the same variance. No se credit, no clip.
  Frames without an edge reading take u_fb.
- **A2 Band Ratio:** u = log2 hypot(D_lim, D_BR). D_BR comes from inverting the derived blur curve with the diffraction correction
  (proto `2026-10-25-band-ratio-level.py`). Floor 0.60 at f/5.6 (the bottom of the earlier grid, pre-set so that almost nothing
  ties at D_BR = 0). Frames without a Band Ratio take u_fb.
- **A3 u_fb:** main's stage-B one-frame u_hat.
- **A4 physical combination:** ridge regression of the stacks' u_geo (human-derived geometry, the physical target, never owner
  grades) on A1, A2, A3 and Ln, leave-one-stack-out for the stack metric, then refitted on all stacks for the other sets.

## Pre-registered winner rule

1. Eligible arms have card 1 and card 2 pooled AUC (owner sharp vs not, all graded frames including motion) at least main's, and
   within-stack Spearman with u_geo at least 0.80.
2. Among the eligible arms, the winner has the highest N within-burst pair accuracy.
3. Tie-break (within 1 point): the higher Spearman with the owner's blind sort of the 17-tile sheet.

Acceptance only, never used to choose: the diag order rows (1262 better than 1261, 1969 better than 1966, 0609 better than 0608).
Reported for each arm:
- ties (share of frames at the arm's best value);
- the cross-set offset (median u of owner-sharp frames per set);
- within-burst pairs on the card real-burst testsets where several graded frames share a burst.

## Results (`<magpie-data>/eagle-edgesat/j_num.py`, `j_num.out`)

Data:
- N: 134 frames, owner grades.
- Card 1: real-burst testset, 149 frames, 28 owner-graded. Bursts by a capture gap of 1.5 s.
- Card 2: real-burst testset, 297 frames, 55 owner-graded. Bursts from the card-2 survey.
- Stacks: 59 stacks, 823 crops.
- Readings: the stored runtime readings.

Within-burst pairs on the cards are few (2 and 13 pairs), so read them as anecdotes.

| arm | stacks within / pooled Spearman | N AUC / pairs | card 1 AUC / pairs (n) | card 2 AUC / pairs (n) | blind sort Spearman (16) | ties at best (N, card 1, card 2) | owner-sharp median u: N / card 1 / card 2 / diag sharp |
|---|---|---|---|---|---|---|---|
| A0 main u_one | 0.740 / 0.567 | 0.546 / 52.2 % | 0.722 / 25 % (2) | 0.447 / 34.6 % (13) | +0.13 | 0.32 / 0.46 / 0.38 | 1.12 / -0.15 / -0.15 / -0.13 |
| A1 log2 4 ew_s | 0.829 / -0.05 | 0.725 / 79.6 % | 0.733 / 25 % | 0.599 / 30.8 % | -0.06 | 0.19 / 0.23 / 0.16 | 2.11 / 1.75 / 1.66 / 2.01 |
| A2 Band Ratio D | 0.700 / -0.33 | 0.830 / 83.0 % | 0.775 / 75 % | 0.618 / 69.2 % | +0.08 | 0.01 / 0.05 / 0.09 | 2.33 / 2.10 / 2.30 / 2.12 |
| **A3 u_fb** | **0.900** / 0.315 | 0.811 / **84.8 %** | 0.765 / 50 % | 0.667 / 46.2 % | +0.49 | 0.01 / 0.01 / 0.00 | 1.17 / 1.67 / 1.65 / 1.48 |
| A4 ridge on u_geo | 0.778 / 0.642 | 0.762 / 84.6 % | 0.604 / 100 % | 0.526 / 30.8 % | +0.65 | 0.01 / 0.01 / 0.00 | 2.11 / 3.27 / 2.88 / 2.74 |

Diag order rows (acceptance):

| arm | 1262 > 1261 | 1969 > 1966 | 0609 > 0608 |
|---|---|---|---|
| A0 | pass | pass | tie |
| A1 | pass | pass | tie |
| A2 | pass | tie (both under the floor) | pass |
| A3 | pass | pass | fail (0.81 vs 0.78, 0.03 octave) |
| A4 | pass | pass | fail |

**Winner by the pre-registered rule: A3, u_fb.**
- Card AUC at least main's: A0-A3 qualify (A4 fails on card 2).
- Within-stack Spearman of at least 0.80: A1 0.829 and A3 0.900 qualify (A2 0.700, A0 0.740 do not).
- Highest N within-burst pairs among A1 and A3: A3, 84.8 % vs 79.6 %.

**Formula and units for sparrow (validate.py H / C / P):**
- u_fb = `field.merged.burst_explain([features])[0]['uhat']`. That is stage B on a burst of one: C = 0 and the burst medians are
  the frame's own values.
- uhat = STAGE_B[0] + bN Ln + STAGE_B[2] C + (Zb z_f) . wz + wles lf les0.
- Units: log2 of the geometric blur-disc diameter in sensor px (stage B's scale, P(D < 3 px) logit). Lower is sharper.
- Ranking key: -u_fb. No clip, no se, no edge path.
- Sparrow's refit arms A1 / A2 of the one-shot spike are this quantity refitted.

**Caveats.**
- Cross-set offset: owner-sharp u_fb is 1.17 on N and 1.65-1.67 on the card eyes (+0.5 octave, the eye-box content floor).
  A single threshold later inherits it.
  - A2 (Band Ratio) has the smallest cross-set spread: owner-sharp medians 2.10-2.33.
  - A2 ranks N almost as well (83.0 %) but fails the pre-registered stack criterion (0.700).
  - If the later threshold step needs one number across sets, A2 is the candidate to revisit, with a lower floor (1969 / 1966
    tie under the 0.60 floor).
- Blind sort: A3 +0.49; A4 is the best at +0.65 but fails card 2.
- Stage B is fitted on owner pair data (merged14 / merged26 refits), so its N and card numbers are not cleanly held out, unlike
  A1 / A2 whose constants come from physics and the stacks.
