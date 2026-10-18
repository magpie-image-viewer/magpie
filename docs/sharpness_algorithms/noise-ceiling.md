# Noise Ceiling (`noise_max`)

[Index](README.md) · code: `field/merged.py` (`noise_max`, `over_noise`, `noedge_level`), `field/cppmodel.py` (`box_level`), `field/rawgate.py` (`score_frames`, `level_withheld`) · version constant `MODEL_V` = `merged12`

## Current input: `merged12n` (2026-10-18)

The ceiling is on `sn_ref`, the reference-exposure noise of the frame, not on `rb_sn`: `SN_MAX` is 13.11, the largest `sn_ref` over the frames of the owner's pair sets (H, C, P, R, V, the ISO 51200 stacks included; the p99.5 is 13.09, no single outlier sets it) ([raw-noise-term.md](raw-noise-term.md)). On the measured pair-crop frames `sn_ref` is 5.17 to 6.18 at ISO 12800, 8.0 to 8.8 at ISO 25600 and 12.3 to 13.1 at ISO 51200, so none of them is capped; only a frame noisier than any labelled frame is capped at *likely* and marked extrapolated. The numbers below are on the `rb_sn` scale of `merged12`.

## Rule: `merged12` (2026-10-18)

The ceiling no longer withholds a level. A frame with RAW noise `rb_sn` above `SN_MAX` 23.23 (the stage-B fit range), or with no measurable edge tile (`fa_tile75` missing), is ranked and scored but **capped at *likely*** (`mg_cap`); it is marked extrapolated. The *overnoise* and *noedge* levels are gone. The text below, with the 8.94 ceiling, describes `merged11z`.

## What it measures

Nothing: it is a limit. The Noise Ceiling is the RAW noise (`rb_sn`) above which the Fusion Score was not calibrated. It is `s0 * 2^hi`, about **8.94**, which is the 98th percentile of the RAW noise of the 854 frames of the retired graded set. Above it the model's noise coordinate `Ln` stays clipped at its top value.

## Inputs and code

`rb_sn` ([raw-noise-term.md](raw-noise-term.md)) and the fitted constants `s0` (2.1004) and `hi` (2.0895).

## Where it enters the score

It only affects frames that have **no edge tile** ([tile-steepness.md](tile-steepness.md)). Such a frame normally gets the level *noedge*. If its noise is also above the ceiling, the level is *overnoise* instead: a withheld level with no score. A frame above the ceiling that does get a p keeps its level and is marked "extrapolated" in the panel. So the ceiling withholds, it never alters a number. (The ALGORITHMS.md row still quotes about 6.77, which is the value before `merged11`; the code gives about 8.94.)

## Strengths and weaknesses

- **It protects against a confident wrong answer.** The overnoise spike (below) found that filling the missing edge and extrapolating the noise term above the ceiling raises the spike's false-sharp rate (a frame more than 6 px out of focus read sharp or likely) to 16 to 28 %, against 4.2 % below the ceiling.
- **It costs coverage at the top of the range.** Frames above the ceiling without an edge get no level at all. The owner's data at those noise levels is thin.
- **The premise is stale.** The ceiling was set from the 854 set, which had only a few frames above it (21, none above ISO 12800), so there was no data to check it against. Since then the owner's pair ratings include stacks up to ISO 51200 (set H, ISO 6400 to 51200), and the Band Ladder weight was fitted on pairs up to ISO 51200. The ceiling is under review in the refit; nothing about it is decided.
- **It is a single number.** It is one constant in the units of the frame's own noise, not an ISO value, so it is the same for every body.

## By ISO band

Not testable on pairs. A frame the rule withholds has no score, so it is in no pair; and a frame above the ceiling that does have an edge keeps its p and is scored like any other. There is no pair table for this page.

What exists instead is an experiment with **agent labels** (physical blur-disc size from the lens focus distance, not human ratings), on two ladder cards, 101 stacks and 4702 frames at ISO 12800, 25600 and 51200, run at `merged11u`; the intervals are stack-bootstrap:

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

Agent-label experiment: [../../notes/2026-10-14-overnoise-spike.md](../../notes/2026-10-14-overnoise-spike.md). Human sets in that note: the retired 854 set had 21 frames above the ceiling, 3 withheld (all graded very soft); the near-miss set N had 31 above and 1 withheld. Neither can decide anything. The 98th-percentile origin is as stated in the refit brief; it was not re-derived here.

## Open questions and history

The ceiling moved from about 6.77 to 8.9 with `merged11` (refit on the Box Shrink grey). Open, and named in the refit design: with pair ratings now up to ISO 51200, whether the ceiling should be refitted or removed, and whether the missing-edge fill should be revisited with human pairs rather than agent labels. A pair test above the ceiling needs pairs where at least one frame lacks an edge tile, which the present sets hardly contain (see the pair counts of `fa_tile75`). Sources: [../../notes/2026-10-14-overnoise-spike.md](../../notes/2026-10-14-overnoise-spike.md), [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md).
