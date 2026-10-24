# 1/120 s card grading result: smear detection and small-box eyes are the two failures

magpie, 2026-10-24. Owner graded 55 of eagle's card2 picks (`notes/eagle/2026-10-24-card2-picks.md`); the 4 x-100EOSR5
blind frames were excluded by the owner. Grades in `magpie-data/card2-grading/ratings.csv`, scorer
`magpie-data/card2-grading/score.py`; per-frame grades stay out of the repository. Model readings = eagle's `picks.json`
(main at 5257188, merged26). Owner grades are human ground truth.

Owner grades: sharp 24 (no motion tag), slight 24 (18 tagged motion), soft 7 (all tagged motion). No very soft.

## Level (main)

| | exact | within one level | too lenient | too strict |
|---|---|---|---|---|
| main with smear cap | 19/55 | 45/55 | 20 | 16 |
| main without smear cap | 20/55 | 42/55 | 26 | 9 |

- Too strict, small-box eyes: 7 of 24 owner-sharp frames read Soft or Very soft (S 20-39); eagle traces these to the
  stage-B fallback when RAW Edge Width has no reading.
- Too strict, false smear caps: 7 owner-sharp eyes capped at Probably sharp by the box smear rule.
- Too lenient, smear: 3 owner-soft motion frames read Sharp (S 98) and 11 owner-slight motion frames read Sharp;
  RAW Edge Width sits at its floor on linear smear (edges along the smear stay sharp).
- In-burst order inverted against the owner in all three test bursts (142, 157, 230): the least-smeared frame ranks
  under smeared S 96-98 frames.

## Smear detectors vs owner motion tags (25 tagged of 55)

| detector | hit on tagged | flag on untagged | missed | flags on owner-sharp |
|---|---|---|---|---|
| box smear rule (shipped cap) | 8 | 10 | 17 | 7 |
| Blur Meter >= 30 px | 15 | 3 | 10 | 1 |
| Blur Meter >= 40 px | 13 | 3 | 12 | 1 |

eagle's pre-registered rule for putting the Blur Meter back in the cap (keep it out if < 60 % of its main-Sharp >= 40 px
frames carry an owner motion tag, or if it flags >= 3 owner-sharp frames): 10 of 13 tagged (77 %), 1 owner-sharp flag.
**Blur Meter passes.** The box smear rule fails on precision (7 false caps on sharp eyes, more than its 8 hits).

Owner grades 7 heavy-smear frames Soft, below the standing "smear caps at Probably sharp" rule: the cap is a ceiling,
but the level itself cannot see smear, so heavy smear needs a measured blur term, not only a cap. Owner decision pending.

Open: static straight-line frames for the Blur Meter false-positive test (owner offered to shoot them).

## Owner decision (2026-10-24, later)

On the open question above, the owner: "drop to soft. I think we can treat smear on the same scale as sharpness."
Supersedes "smear caps at Probably sharp, not lower": a smeared frame never reads Sharp, and the measured smear length
enters the blur estimate on the same px scale as defocus (units converted, e.g. a box smear of length L against an
equal-disc diameter D by equal variance: sigma = L / sqrt(12) vs D / 4, so D_eq = 1.155 L), so heavy smear can reach
Soft. STATUS.md changes when the build lands.

## Correction (2026-10-24, sparrow spike `sparrow-fallback-recal` d54df1f)

The "7 of 24 owner-sharp frames read Soft or Very soft" row above used eagle's collected card features, which lack
RAW Detail (`lum_z2_log10`). On a fallback frame (no RAW Edge Width) `merged._box_z` fills z_x_E from RAW Detail when it
is present, else from the MAIN median, which reads softer. With the viewer's own first pass (RAW Detail present), 5 of
the 6 owner-sharp fallback frames read Probably sharp (S 48-54) and one (102/R52_0435) Very soft; 102/R52_1694 takes the
edge path (texture) and reads Soft. Non-motion owner frames on the viewer pass: 29/51 exact, 49/51 within one level.
The smear findings (edge path blind to linear smear, box rule false caps, Blur Meter rule pass) do not depend on RAW
Detail and stand.

Also found: the fallback level depends on the burst (u_sb uses burst medians and C): on the card, 110 of 297 fallback
frames change level between in-burst and alone; the edge path is burst-independent (0 of 2462). One-shot rule
violation, to fix in the next model build. Feature producers that do not fill RAW Detail (pairscore, possibly
track.measure) give the same frame a different fallback level.

## Owner decision (2026-10-25)

After eagle's card3 check (`notes/eagle/2026-10-24-card3-straight-lines.md`: the equal-variance smear conversion puts 17
of 18 owner-slight smears at Very soft) the owner agreed to eagle's proposal: smeared frames (Blur Meter >= 40 px, a
value at the exposure cap never counts alone) never read Sharp; the smear length where Soft starts is calibrated from
owner grades on frames not used in the test, not from the physical conversion.
