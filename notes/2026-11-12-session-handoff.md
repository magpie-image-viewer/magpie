# Session handoff, 2026-11-12 (magpie)

Where the high-ISO review and the maths audit of 2026-11-11 and 12 stand, and what comes next. Read with
`notes/2026-11-11-high-iso-review.md`, `notes/2026-11-11-maths-audit.md`, `notes/eagle/2026-11-11-cutoff-two-limit.md`,
`notes/eagle/2026-11-11-audit-spikes.md` and `docs/STATUS.md` (open items 16 and 17).

## Shipped

- **Noise-only SD of the Detail SNR and the Empty Target bounds** (`GATE_V` g27, `CACHE_V` c32, track `VERSION` t37; merge 703918d;
  sharplib merge 52b411f, rebuilt in place). Owner on the gate: "Merge, all good." Gate numbers in `docs/STATUS.md`, "g27 numbers".
  Known cost: frames whose fine-band z sat between 3.0 and about 3.5 lose the RAW Edge Width bound (R52_6581, the one top-5 flip;
  R52_1043 in the N set).

## Tested and closed

- Cutoff content term: the two-limit form and the joint model both failed their pre-set rules. The gate G06 waits for an owner
  decision on R52_1018 (STATUS open item 16).
- RAW Edge Width as a credible bound: killed; the hard minimum stays.
- Posterior grid start: kept from -0.5, stated as a prior.

## Next, in this order

1. **Box Edges range correction** (STATUS item 17). Synthetic evidence only so far: a 0.7 px edge reads 0.44 log2 less steep at a
   contrast of 8 noise sd, 0.10 less at 31 sd (ISO 12800). Facts for the build:
   - The steepness is MG / RG in two places of sharplib `src/kernels_impl.inl`: the main measurement (near "legacy es_q50 / es_q75 /
     es_max") and `legacy_es_q75` (`collect_px`, `collect`). RG is the 11 x 11 max - min of the 2 x 2 binned grey (not of the blurred
     image). A pixel must pass both the fixed 40-level floor and the Noise Range Floor map (`sharp_measure_tiles_nf`).
   - The Noise Range Floor is 8 sd of the binned grey noise per grey level (`rawcrop.noise_range_floor`, `NRF_K`); the noise excess
     of an edge window is 3.7 to 4.7 sd (eagle), so the correction is RG - c x floor / 8 with c from the same patches, scaled for an
     edge window; no constant set on named frames.
   - Edges just above the floor are over-corrected in the emulation (+0.24 to +0.38 log2 at 8 sd, selection bias): measure this on
     real frames before choosing where the correction fades in.
   - Build it behind a switch (as the Border Taper: its own export, a tag in `GATE_V` and `CACHE_V`), test on the through-focus
     ladders and the H pairs at ISO 6400 and above, on the Burst Octaves reference (in-focus H peaks read 0 of 8 Sharp today), then
     refit the Box Edges line and run the full gate.
2. **Frame Noise slope** (`sharp_raw_noise_frame2`, already in sharplib; one line in `field/framenoise.py`, `SYM`, plus
   `cppbox.REQUIRED_EXPORTS`). It failed the eye rule alone (R52_1018, 46.6 to 43.9) because a larger slope strengthens the Box Shrink
   and Box Edges reads about 3 % lower. Switch it on in the same change as the Box Edges line refit of step 1, not before.
3. **Box Edges line refit**: `analysis-scripts/levelcheck/collect_be2p.py` then `refit_be2p.py`. The frame lists of
   `<data>/eagle-content-correction/` still use the old `shoots/` layout: map them with `$MAGPIE_RAWS/_moves/resolve.py` (it resolved
   `shoots/2026-October-14-highiso/R52_6196.CR3` to `groundtruth/pairs-H/`); the card ladder frames may need the offload SSD.
4. **One Airy definition**: `merged.airy_px` (EXIF f-number, 0.958 um per stop) against `diffraction.sigma_airy` (N (1 + m),
   0.55 um). Small; its own branch and gate (`MODEL_V`).

## Things a new session should know

- The offload SSD must be mounted for the card rule and 65 of the 199 N frames (`MAGPIE_OFFLOAD` in `<data>/agent-env.sh`). The
  level check no longer crashes without it, but the card rows then read "missing".
- Level shares: `testsets/shares-cards/card-101EOSR5` is on neither drive and 186 of the 905 frames of
  `shares-card-100EOSR5.list` are missing, so the shares run on four shoots (park1, park30sep, card-102, cam0929-card1):
  `mh_truth.py shares --shoots park1,park30sep,card-102EOSR5,cam0929-card1`. The six-shoot numbers in STATUS can not be reproduced
  until those frames are back.
- `mh_truth.py gate` runs both trees on one library (`MAGPIE_SHARPLIB_OVERRIDE`). That is sound only while the base tree's exports
  are unchanged in the new library, which is why both sharplib fixes are new exports.
- Outputs of this work: `<data>/hiiso-review-2026-11-11/`, `<data>/audit-snr-sd/`, `<data>/noise-fixes/` (gate2 is the merged
  gate), `<data>/eagle-cutoff2/`, `<data>/eagle-audit-spikes/`.
