# R1 cross-type DPAF probe (2026-10-06)

Question (user): the EOS R1 has a cross-type dual-pixel AF sensor, where some pixels are split at 90 degrees to the
others. Does the summed photo RAW show that layout, any per-site inconsistency, or anything our RAW features must
correct for?

Data: 36 frames. R1 from two bodies (ISO 100, 640, 12800-102400; the high-ISO ones are night scenes), controls from
the R5 (2 bodies), R5 Mark II (lossless, C-RAW) and EOS R (4 bodies). Throwaway scripts and tables are in the scratch
area (`$MAGPIE_SCRATCH/rawnoise/r1-cross/`). No labels involved; everything is a measurement.

## Verdict

The summed RAW shows no trace of the rotated pixels. Every R1 test is as clean as the controls or cleaner. Nothing
R1-specific is needed in our features. Caveat: if the two photodiode halves are summed before the ADC, a normal RAW
cannot show the layout at all; only a dual-pixel RAW or the AF readout could (none available).

## Findings

- Decode: crxfast matches rawpy bit for bit over the full mosaic (10 R1 frames, 1 R5 frame).
- Layout: sensor 6160 x 4144; masked areas are 128 columns left and 120 rows top only; Dark Strip columns 8-118; same
  CFA order as the controls.
- Periodic per-site pattern (fold over P x P, P = 2-64): masked strips chi2/dof 1.5-4.8 on the R1 vs 19-138 in the
  R5 Mark II and EOS R left strips. Bound on a repeating per-site gain difference on the R1 at ISO 100: below 0.010 %
  (P4) to 0.13 % (P64); controls at P4 are 0.03-0.12 %. Aperiodic layouts and row groups longer than 64 px are not
  covered.
- Stacked dark strips (9 frames): about 6 % fixed pattern, spatially white, no hot-pixel tail (the R5 has one).
- Spectra: flat in every R1 plane and in G1-G2; an EOS R control shows a banding cross, the R1 none.
- Direction (H vs V response of G1 against G2): the R1 sits inside the control spread (about +/-5-10 % resolution,
  scene-sensitive, 4 textured R1 frames).
- G1 vs G2: gain difference -0.26 to +0.39 % on the R1, same as the controls; the difference is mostly an additive
  offset at low signal.
- Noise slope a/(ISO/1000): R1 1.36-1.81 (median 1.44) vs R5 2.76-3.33 and R5 Mark II 2.69-3.58. Consistent with the
  larger R1 pixel (inferred from published pitch). Any gain prior or sanity range must be per body.
- Coherence on the R1 Dark Strip: G1xG2 and GxRB both at the null (the R5 Mark II has a GxRB floor of 0.50-0.85 there).
- Black level: 512 at ISO 100, 2048 above; the tag black is up to 30 DN above the measured strip black at high ISO;
  rows 0-40 of the top margin carry their own offset. Clipping is hard at 16383 in every channel.

## Proposal from this probe (untested)

For all bodies, the Dark Strip G1/G2 black difference does not carry over to the image area (R1 strip G2-G1 is +2 to
+6 DN while image G1-G2 is about 0; the R5 Mark II has the opposite sign). Any G1/G2 feature at low signal should
subtract one common green black instead of separate G1 and G2 blacks. Test it before adopting it in rawdetail v2.
