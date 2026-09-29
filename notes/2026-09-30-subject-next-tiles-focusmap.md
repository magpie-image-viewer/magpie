# Parked: Subject Score with tile count and Focus Map (2026-09-30)

Approved by the user, parked for a later day. Builds on the Box Ellipse / best-variant change (notes/2026-09-30-subject-ellipse.md).

## Problem

At ISO 12800 and f/11–16 the five-coefficient Subject Score cannot lift sharp frames to the sharp band. On the 7 stacks, subject p is below the AF-box p on 16 of 32 sharp frames, against the rule that a subject zone holding the sharp part must not score lower than the AF box. The sharpest-zone features barely differ (es_c about 0.19 sharp against 0.18 soft).

## Plan

Add two features to the Subject Score model, refit, re-check the rule:

1. Tile count of the subject (`tiles_q` on the `_best` / mask features): about 59 on sharp frames against 5–9 on soft ones.
2. Focus Map over the subject (field/focusmap.py): the area-weighted 90th percentile of chunk p over the chunks overlapping the mask, with the chunk side scaled to the mask box (512 px is too coarse for small subjects, 128 px hurts large ones; no fixed size wins).

Refit as before (ridge logistic, numpy): the user's rated frames dominate, stack frames at a small weight (0.05). Bump the tracker and cache versions, update docs/viewer/ALGORITHMS.md and FOCUS-MODEL.md.

Check: rated-frame AUC leave-one-burst-out must not drop; stack AUC, peak-frame error, the AF-box rule on sharp frames, timing.

## Evidence from the map study (agent labels, not human ratings)

- Owl, ellipse mask, current score AUC 0.925. Focus Map q90 at 256 px: 0.999 (+0.075, CI excludes 0); at 512 px: 0.985. Current score plus Focus Map, leave-one-stack-out: 0.996. Within-stack rank agreement with the sharpness curve 0.09 rises to 0.77.
- Other subjects (hand masks): the Focus Map alone ties or loses slightly (−0.004 to −0.015 macro AUC), so it is an added feature, not a replacement.
- Defocus Map: cell count fails on two subjects and costs 1.6–3.8 s per frame; blur sigma inverts at ISO 12800 (AUC 0.18–0.41) because noise cells pass its gate. Not used.
- Cost of the Focus Map: about 120–150 ms full frame, 5–50 ms on the subject box only.
- Caveat: labels and map features both measure high-frequency energy, so near-1.0 AUCs are partly agreement by construction. One owl scene plus toys, one camera and lens; no low-ISO f/11–16 stack yet.
