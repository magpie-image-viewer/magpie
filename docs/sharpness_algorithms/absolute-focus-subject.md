# Absolute Focus, subject stage (`focus_abs`, `p_bird`, Subject Veto)

[Index](README.md) · code: `field/focus_abs.py` (`classify`, `p_bird`), `field/cppmodel.py` (`classify_row`, `WRONGPART`) · version constant `MODEL_V` = `fa4h` (`fa4g` with `MAGPIE_WRONGPART=1`)

## What it measures

Whether the subject itself, not only the AF box, is sharp. When the detector (Subject Detector, YOLO11m-seg) finds a subject near the box, the stage computes `p_bird`, a logistic of the box's p_sharp, the outline blur of the subject boundary (`fa_s_ob25`) and the subject-boundary edge feature (`fa_s_bf25`). It is used when the boundary has at least 50 measured pixels. The **Subject Veto** reads it: with `MAGPIE_WRONGPART=1` a box that reads sharp while `p_bird` is below 0.5 becomes the level *wrong part sharp* (the box is crisp, the bird is not). The earlier box model of the same module (`fa2`, the first absolute rating) is no longer a backend of its own.

## Inputs and code

The AF box and the detector's subject mask. The stage only runs with a subject, and the detector runs only on demand (T or AutoSubject), never in the default pass.

## Where it enters the score

**It does not enter the Fusion Score at all.** It acts on the level only: without a subject the level passes through unchanged. The *wrong part sharp* level is **off by default since 2026-10-10** (owner decision); with the switch off, the veto gives the level of `p_bird` alone for a box with a bird boundary: 0.8 or more *sharp*, 0.5 or more *likely*, else *unsure*.

## Strengths and weaknesses

This page cannot say. **It is not testable on the owner's pair ratings.** The pairs compare two frames on one user-supplied box or crop; the subject stage needs a detected subject and produces a level, not a score that ranks two frames of a pair. No pair table is possible, so the ISO and content tables below are marked untested.

What the older record says, from the 854 frames graded when they were ground truth, and not from pairs: `fa_s_bf25` separated a soft bird from a sharp one when the box was crisp, with an AUC of 0.911 against the frames rated *wrong part* (`fa_s_bb` 0.869). That set is retired and the figure is a history note, not a current measurement. Details: [../viewer/FOCUS-MODEL.md](../viewer/FOCUS-MODEL.md).

- **Useful where the AF box lags the bird** (the case it was built for); its decision is a veto, so it can only lower a level.
- **Off by default**, so the shipped viewer shows no *wrong part sharp*.
- **Needs the detector**, which costs time and is not in the default pass.
- **Not covered by pair evidence at any ISO or content type.**

## By ISO band

Untested. No pair rating exists for the subject stage at any ISO band.

## By content type

Untested.

## Evidence

None on pairs. Historical evidence was on the retired 854 set (human grades, now unusable as ground truth). Scoring rule of 2026-10-17: every algorithm runs on the box or mask the user provides, and a frame with no target stays unrated.

## Open questions and history

Open: a pair-based test of whether the veto helps needs bursts rated twice, on the AF box and on a subject mask, with the owner's picks. History: the subject stage was an automatic part of the level until the owner asked for the check to be hidden on 2026-10-10 (`fa4h`); see the Recently removed table of [../STATUS.md](../STATUS.md).
