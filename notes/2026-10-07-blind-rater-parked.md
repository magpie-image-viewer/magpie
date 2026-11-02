# Blind rater (parked, 2026-10-07)

> **Historical, not a current plan (2026-11-03).** Blind Pair Rating now supplies the primary human ground truth; the
> owner is not pursuing this separate single-frame rater. Pair comparisons do not by themselves establish absolute levels.
> See [Pair Rating evidence](../docs/sharpness_algorithms/pair-ratings.md).

Parked by the user ("Blind rater - for later"). Idea from the user, for when more ratings are needed.

## Plan

- Frames: a random sample of unrated shots across all relevant folders and the three ISO bands
  (<1600, 1600-5000, >=6400), at most 3 frames per burst. About 150 frames (about 10 minutes of rating).
- Blinding: render one crop per frame to a JPEG named by a random id, shuffle the order. The id-to-file key is kept
  in a separate file the page never shows. The CR3 files are not copied or touched.
- Page: a 100 % crop around the AF box or subject plus a small whole-frame context view; buttons Soft / Mid / Sharp
  and Skip; swipes and Undo on the phone.
- Analysis: per reading (RAW v1, v2, n1, n4, JPEG, Fusion) the Spearman rank correlation with the 3-level label and
  the AUC soft vs sharp (mid kept apart), burst bootstrap CI, per ISO band. The reading that agrees best wins.
