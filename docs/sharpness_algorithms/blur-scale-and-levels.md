# Blur Scale and the levels (`LIMITS_PX`, `LEVELS`)

[Index](README.md) · code: `field/blurscale.py` (`LIMITS_PX`), `field/merged.py` (`LEVELS`, `level`) · version constant `MODEL_V` = `merged12`

## Current levels: `merged12` (2026-10-18)

Four levels, *sharp*, *likely*, *soft*, *very soft* (`merged.LEVELS`), from the blur width $\hat u$ rather than from cuts on p. A frame takes the worse of two rules: the relative rule ($\hat u$ minus the burst's smallest $\hat u$, in log2 px) and the absolute rule ($2^{\hat u}$ against the caps hypot($L_k$, Airy), where $L_k$ = 1.5 / 3 / 6 px is the Blur Scale below and the Airy width is 0.958 µm · N / sensor pitch, both from EXIF). The scale therefore follows camera, lens, aperture and noise: a 20 MP body has a larger pitch and so a smaller Airy width in sensor px. Set B (default): relative cuts 0.25 / 0.75 / 1.5; set A (`MAGPIE_LEVELS=A`): 0 / 0.15 / 0.70 with caps 3 / 6 / 12 px. *Unsure* is only an errored frame. `J5` levels: sharp at p 0.82, likely at 0.45, else soft (`J5_CUTS`). Level shares (sharp / likely / soft / very soft, set B), 697-frame validation set at runtime (AF box, burst registration on, Green Detail and Burst Octaves where the pass ran): 14.5 / 37.7 / 29.1 / 18.7 %; the 321 frames with a registered Green Detail: 22.7 / 35.8 / 24.6 / 16.8 %; the prototype without Green Detail and Burst Octaves gave 21.7 / 49.2 / 25.8 / 3.3 %, and set R's judged crop 25.9 / 42.8 / 19.2 / 12.1 % (the runtime validation shares are not near R's). The text below is the `merged11z` description (cuts on p, three levels) kept as history.

## What it measures

The step from a probability to words. The **levels** cut the Fusion Score: *sharp* at 0.82 or more, *likely* at 0.45 or more, else *unsure*. The **Blur Scale** is how the owner's grades are defined in pixels: Sharp up to 1.5 px, Slight 1.5 to 3, Soft 3 to 6, Very soft above 6, as the diameter of the blur disc at 100 % (`LIMITS_PX = (1.5, 3.0, 6.0)`).

## Inputs and code

The Fusion Score `p` for the level; the physical grade limits for the scale. The reference swatches of the viewer draw the scale (`blurscale.swatch_png`).

## Where it enters the score

After the score: it does not move `p`. It classifies it. The withheld levels (*noedge*, *overnoise*, *nodata*) replace the level when the score is missing or out of range ([noise-ceiling.md](noise-ceiling.md)).

## Strengths and weaknesses

This page has no agreement table. **Pairs cannot test an absolute level.** A pair gives an order within a burst, and an order fixes neither the intercept of the logit nor the noise weight, so the cuts 0.82 and 0.45 cannot be validated or refitted on pairs alone.

What can be measured is the level against absolute reads of frames with a pixel reading (set R, 275 frames in 37 bursts; the pixel reading `D` is **derived** from a fit to the owner's pair picks, not a direct human grade):

- The median `D` of frames called *sharp* (0.82) is 2.37 px, and of the next level (0.45) 3.06 px.
- At the 0.82 cut: **purity** (the share of frames called sharp that are under 3 px) is 0.870 and **reach** (the share of all under-3-px frames that are called sharp) is 0.667. On the earlier 2026-10-14 set R1 (347 frames) the figures are 0.902 and 0.654.
- Leave-one-burst-out Spearman of the shipped logit against `D`: 0.693 [0.563, 0.800]; a two-part model, 0.652 [0.492, 0.787]; the pair-strength refit alone, 0.361 [0.174, 0.579]. The shipped logit places frames across bursts best.

Reading these: the sharp level is reasonably pure and reaches two thirds of the sharp frames on field bursts. The owner prefers a strict level; the stated target is a purity near 0.90.

## By ISO band

Untested for the cuts as such. The set R figures above are field bursts at ISO 400 to 12800 with no ISO split.

## By content type

Untested.

## Evidence

Pilot of the refit ([../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md), section 4); level cuts [../../notes/2026-10-07-level-cuts.md](../../notes/2026-10-07-level-cuts.md). The pixel reading is derived from a pair fit in the pilot and carries its own error (median standard error 3.7 log2 px on the stacks, which is why stacks are not used here).

## Open questions and history

The refit design keeps the absolute level on the shipped base logit until the owner rates anchored sharp-end data. A two-part model (level from a calibration of the burst median, spread from the refit's centred term) is planned and untested; it waits for anchored sharp-end ratings. The `soft` level was removed on 2026-10-13 (three levels now).
