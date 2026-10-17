# Blur Meter

[Index](README.md) · code: `field/blurmeter.py` (`ENABLED`, `rate_crop`, `rate`), `field/fastframe.py` (`analyse`), `af_viewer.py` (`set_blur_meter`, `POST /api/blurmeter`) · experimental, off by default

## What it measures

The motion blur of a frame: a smear length in full-resolution pixels, a direction, and a level (*none* below 15 px, *slight* to 30, *visible* to 60, *heavy* from 60). It looks at tiles of the box that hold an edge and measures how the increment variance grows with the lag along four directions; the lag where the slope falls through 1.5 is fitted as an ellipse, and the smear length is the anisotropic excess of its two axes, capped by the exposure time times a maximum image speed (a smear cannot be longer than the image moves while the shutter is open). The across-blur axis is reported as well, as the softness whatever its cause.

## Inputs and code

The crop the default pass has decoded already, binned to at most 700 px, at most 12 tiles. Details are in the [ALGORITHMS.md](../viewer/ALGORITHMS.md) row.

## Where it enters the score

**It does not.** It is a separate rating beside the focus score, off by default (Settings, Experimental). The earlier attempt to put motion into the Fusion Score is in [../../notes/2026-10-11-motion-into-fusion.md](../../notes/2026-10-11-motion-into-fusion.md).

## Strengths and weaknesses

It cannot be tested on the owner's pair ratings: the pairs ask which frame is sharper, not which frame is smeared by motion, and the data has only 24 pair rows carrying a motion mark (so motion is untested in every table of this folder). No pair table exists.

What exists is an older evaluation with its own labels (the motion-blur rating of 2026-10-04 and the smear-ellipse evaluation of 2026-10-11), not on pairs: the smear-ellipse evaluation ended in a kill at its second step (the pooled AUC difference against `merged9` was +0.002 [-0.001, +0.005], on the retired set). Those numbers are not pair agreement and are not a current measurement.

- **Cheap and automatic**: no extra decode.
- **A long smear is hard to see**: small tiles cannot read a long smear, and a value at the limit shows as "at least N px".
- **Experimental and off**: the owner has not adopted it.

## By ISO band

Untested.

## By content type

Untested. Motion is the one content type the whole folder cannot cover.

## Evidence

[../../notes/2026-10-04-motion-blur-rating.md](../../notes/2026-10-04-motion-blur-rating.md), [../../notes/2026-10-11-smear-ellipse-eval.md](../../notes/2026-10-11-smear-ellipse-eval.md). Not pair evidence.

## Open questions and history

Open: rate motion pairs ("which frame has less motion blur") so that the reading can be scored the way the others are. The refit design lists motion-marked frames among the content still missing (only 24 rows).
