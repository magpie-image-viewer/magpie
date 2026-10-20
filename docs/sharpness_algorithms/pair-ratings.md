# Pair ratings: the evidence behind every table

[Index](README.md) · code: `field/pairs.py` (Pair Rating), `viewer/pairs.html`, `analysis-scripts/pairval/validate.py`

## What a pair is

The Pair Rating page shows two frames of a burst (or stack) at the same crop and the owner picks the sharper one, in the classic flow or in a 6-answer gap mode (range pairs across the burst and sharp pairs near its peak). Ground truth since 2026-10-17 is these picks and nothing else; the 854-frame graded set is retired. Agent labels (physical blur from the lens focus distance, content tags) are never mixed in without the label "agent"; the content-tag tables of the algorithm pages were removed on 2026-10-18 because the tags cannot be recomputed from the picks.

## Sets

| Set | Content | Decided pairs / bursts | ISO | Notes |
|---|---|---|---|---|
| H | high-ISO focus stacks (2026-10-14) | 1108 / 21 | 6400 to 51200 | the Burst Octaves weight and tile size were chosen partly on H |
| C | card stacks, classic flow and 6-answer gap mode | 323 / 38 | 100 to 25600 | the gap-mode pairs were chosen by Burst Octaves: biased toward it |
| P | AF-pulse field bursts, gap mode | 47 / 9 | 400 to 6400 | owner exclusions applied |
| V1 | validation windows of 12 frames (2026-10-18) | 10 / 2 | | very small |
| V2 | validation windows of 8 frames, mode `gapval2` (2026-10-18) | 62 / 18 | | small; 15 repeated pairs: 7 the same, 2 flipped, 6 cannot-tell |
| R | field pairs from the 2026-10 picks | 903 / 44 | 400 to 12800 | Green Detail and Burst Octaves weights fitted on these picks; owner exclusions applied |
| N | near-miss absolute grades (not pairs) | 200 frames / 13 bursts | | human grades, not pairs |

Recomputed on 2026-10-18 from the picks as they stand that day: 2453 decided pairs in 132 bursts (picks copies in the scratch area, never the live ratings file). The earlier tables split C into C-full, C-range and C-sharp and P into range and sharp; the validator now reports each of C and P as one set.

## Read rules

- Undo is replayed.
- A `rerate` row supersedes the earlier gap rows of its burst.
- The last answer of a pair wins.
- T, anchor and review rows are dropped.
- Set C: items 36 to 40 are excluded by the owner; set P has owner exclusions as well. The full list is in [../../notes/2026-10-17-nn-training-data-handoff.md](../../notes/2026-10-17-nn-training-data-handoff.md).
- On set R, items 23 and 26 are out; items 27 and 2 were kept in a sensitivity run (no material change in the results).

## Verdict rows

A burst can also be settled by one verdict of the whole order (`verdicts.csv` beside `picks.csv`: `time,item,burst,choice,moved,order,pipeline`; `choice` is `bl`, `fu` or `neither`, `moved` the frames the owner placed by hand, `order` the final order of the whole burst, sharpest first, file names separated by spaces; the last row of a burst wins). The row is the owner's order of that burst. It makes no pair answer and the pair statistics never include it. `field.pairs.verdict_orders(path_or_state_folder)` returns `{burst: {item, choice, order, moved, time}}` so analysis scripts can use verdict and pair-derived orders alike; `choice` records which model's order the owner took as the starting point.

## Scoring and statistics

Every frame is scored on the 480 px crop the owner judged, with the runtime functions (`field/pairscore.py`, `merged12n`). Burst-relative terms are computed over the judged frames only. Agreement is the share of decided pairs where the higher score is the picked frame. Intervals: cluster bootstrap with 2000 draws, the cluster being the scene (the burst when a group has fewer than 6 scenes). With only 6 scenes in set H, an interval there can be narrow although the scene count is small; read set H with that in mind. Paired differences use the pairs both readings score. A shuffled-label control of the refit gives 50.3 [48.2, 52.0]. The owner's own repeat agreement: H 41 of 42, C 117 of 120, P 10 of 11, R 47 of 61 (77 %).

## What pairs cannot test

- **The absolute level.** Pairs fix only differences within a burst: the intercept and the noise weight are not identified, so [Blur Scale and levels](blur-scale-and-levels.md) rest on anchored ratings.
- **Algorithms that produce a level or a rating rather than a ranking score**: the subject stage ([absolute-focus-subject.md](absolute-focus-subject.md)), [Diffraction Correction](diffraction-correction.md) as a stand-alone reading, and the [Blur Meter](blur-meter.md).
- **Motion**: 24 motion-marked rows only.
- **Frames with no target**: unrated by rule.

## Where the files are

Per-frame scores and the pilot outputs are in the scratch area of the refit run (not in the repository). The README lists the sources: [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md).
