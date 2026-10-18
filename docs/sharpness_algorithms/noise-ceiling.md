# Noise Ceiling (`noise_max`)

[Index](README.md) · code: `field/merged.py` (`noise_max`, `over_noise`, `no_edge`, `cap_why`, `SN_MAX`), `field/cppmodel.py` (`box_level`), `field/rawgate.py` (`score_frames`) · version constant `MODEL_V` = `merged12b`

## Current rule: `merged12b`

The ceiling no longer withholds a level. A frame with RAW noise `rb_sn` above `SN_MAX` = 23.23 (`field/merged.py:198`; the p98 of the stage-B fit rows), or with no measurable edge tile (`fa_tile75` missing, `merged.py:374-380`), is ranked and scored but **capped at *likely*** and marked extrapolated (`merged.py:383-400`, `over_noise`, `cap_why`; the over-noise reason comes first when both hold). The *overnoise* and *noedge* levels are gone. The noise coordinate `Ln` is clipped to [-0.211, 2.089] (`noise_term`, `merged.py:417-422`), i.e. `rb_sn` of about 1.8 to 8.9, so frames between 8.9 and 23.2 are scored at the top of the fitted `Ln` range without a cap. The older 8.94 ceiling (`s0 * 2^hi`) and the 6.77 before it belong to `merged11z` and earlier.

## What it measures

Nothing: it is a limit. `SN_MAX` is the RAW noise (`rb_sn`, 8-bit units of the Scoring Tone) above which the stage-B fit has no frames.

## Inputs and code

`rb_sn` ([raw-noise-term.md](raw-noise-term.md)) and the constant `SN_MAX`.

## Where it enters the score

Only as a cap on the level, never on the number: a frame above `SN_MAX` keeps its logit and rank, its level is at most *likely* (`mg_cap`), and the panel marks it "extrapolated". The same cap holds for a frame with no edge tile ([tile-steepness.md](tile-steepness.md)), whatever its noise.

## Strengths and weaknesses

- **It protects against a confident wrong answer.** The overnoise spike (run at `merged11u`, below) found that filling the missing edge and extrapolating the noise term above the old ceiling raises the spike's false-sharp rate (a frame more than 6 px out of focus read sharp or likely) to 16 to 28 %, against 4.2 % below it.
- **It costs a level, not coverage.** Frames above the ceiling or without an edge are ranked and have a level, capped at *likely*; they cannot reach *sharp*. The owner's data at those noise levels is thin.
- **The data behind it is thin at the top.** `SN_MAX` is the p98 of the fit rows, a few frames at the highest ISO. The owner's pair ratings reach ISO 51200 (set H) and a pair test above the cap needs pairs where a frame is capped, which the present sets hardly contain.
- **It is a single number.** It is one constant in the units of the frame's own noise, not an ISO value, so it is the same for every body.

## By ISO band

Not measured on pairs on this page. The cap changes a level, not a score: a capped frame keeps its logit, so a pair agreement (which compares scores) does not see it, and `validate.py` has no column for it. There is no pair table for this page.

What exists instead is an experiment with **agent labels** (physical blur-disc size from the lens focus distance, not human ratings), on two ladder cards, 101 stacks and 4702 frames at ISO 12800, 25600 and 51200, run at `merged11u` (before the cap replaced the withheld level, so the rows below are history); the intervals are stack-bootstrap:

| Condition (frames) | False-sharp rate (frame more than 6 px out read sharp or likely) |
|---|---|
| Below the ceiling, ISO 1600 to 6400 (1051) | 4.2 % [2.6, 5.9] |
| Today's rule above it, 1 to 1.5 ceilings (332) | 3.0 % (low by construction: no level) |
| Missing edge filled, Ln held, 1 to 1.5 ceilings | 21.7 % [13.8, 31.3] |
| Same, 1.5 to 2 ceilings | 23.4 % [11.9, 34.9] |
| Same, above 2 ceilings | 16.1 % [8.7, 23.3] |
| Missing edge filled and Ln unclipped, the three bins | 22.9 %, 28.3 %, 25.0 % |

At ISO 51200 the filled variant is the worst (53.8 % false sharp at 1 to 1.5 ceilings), on two stacks only. Recovery of truly sharp frames (under 3 px) above the ceiling is 60.0 % under today's rule (15 frames) and 93.3 % [75.0, 100.0] with the fill. Many cells rest on one or two stacks, so zero-width intervals there are not certainty.

## By content type

Untested. The spike did not separate content. Its crops show that a crisp edge gives a usable p even at 2.5 ceilings (a 25600 stack), while a textured scene without a clean edge, filled, reads *likely* or *sharp* on frames 3.5 to 10 px out.

## Evidence

Agent-label experiment: [../../notes/2026-10-14-overnoise-spike.md](../../notes/2026-10-14-overnoise-spike.md). The note's human sets belong to the retired 854 set and the near-miss set N and decide nothing. The 98th-percentile origin of `SN_MAX` is as stated in `field/merged.py:198`; it was not re-derived here.

## Open questions and history

The ceiling moved from about 6.77 to 8.9 with `merged11` (refit on the Box Shrink grey) and became the 23.23 cap with `merged12` (a cap, not a withheld level). Open: whether `SN_MAX` should be refitted or removed now that pair ratings reach ISO 51200, and whether the missing-edge fill should be revisited with human pairs rather than agent labels. Sources: [../../notes/2026-10-14-overnoise-spike.md](../../notes/2026-10-14-overnoise-spike.md), [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md).
