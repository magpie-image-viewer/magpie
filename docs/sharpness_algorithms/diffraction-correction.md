# Diffraction Correction

[Index](README.md) · code: `field/diffraction.py` (`terms`, `lib_row`, `subj_row`, `tile75`, `r2_shift`), `rawfeat.posterior`; switch `MAGPIE_DIFFRACTION`; stored in `diff`, `diff_neff`, `diff_sa`, `diff_dr2`

## What it measures

The blur that the aperture alone puts on a frame, taken out of the readings, so that a level means "the frame can not physically be sharper than this". From the file only: the EXIF f-number N, the pixel pitch from the focal-plane resolution tags, the magnification from the focus distance (thin lens), and `N_eff = N * (1 + m)`. The exact polychromatic diffraction MTF of a circular pupil over 450 to 650 nm gives the Airy width.

## Inputs and code

EXIF and maker-note tags only, no camera tables. The result column `diff` says what was used: *abs*, *abs-m0* (no usable focus distance), *abs-mhigh*, *none* (no f-number or sensor size: the old values exactly), *off*.

## Where it enters the score

Inside three inputs of the [Fusion Score](fusion-score.md): `fa_p` and `fa_tile75` lose the Airy width from their edge widths, and `lum_r2post` uses its ratio minus the expected diffraction shift `delta_r2`. `lum_z2_log10` is not corrected. It has no weight of its own.

## Strengths and weaknesses

This page has no pair table. **It is not testable on pairs as a reading**: it is a correction inside other readings, and a pair never compares a corrected with an uncorrected score on its own. The only measurement is an ablation on the retired 854 set: scaling the correction by 0, 0.5 or 1 moved the AUC by less than 0.001.

- **It does not matter for the ranking measured so far.** The ablation was on the retired set; no pair ablation was run.
- **It matters for the meaning of the absolute level at small apertures**, where diffraction is a large part of the blur. This is derived, not measured.
- **It depends on the focus distance tag** and on the f-number, and so does nothing for files without them.

## By ISO band

Untested. The correction depends on aperture, not ISO.

## By content type

Untested.

## Evidence

An ablation on the retired 854 set, per the refit design note ([../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md)).
## Open questions and history

Open: a pair ablation (same pairs, the correction off) would say whether it helps the pair ranking; the pilot's pair scores were computed with it on. History: introduced with `lib3g16e`, `merged6` and `CACHE_V` `c2`, as listed in the ALGORITHMS.md row.
