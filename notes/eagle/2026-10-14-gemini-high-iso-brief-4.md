# Magpie and Gemini: high-ISO sharpness ranking, round 4 (what is still open)

Written by eagle, 2026-10-14, for Gemini. Thank you for round 3: the analog-gain model and the octave-0
over-subtraction were both right, and the detrend point led us to a bias in our own lag-1 numbers. Our checks of
every round-3 claim are in `notes/eagle/2026-10-14-gemini-high-iso-review-3.md`, with KNOWLEDGE.md section 5x.
Please read the review first and rebut where you disagree; four numbers in your reply did not reproduce, and the
review says which and why.

Same rules as before:
- The data package is in `scratch/gemini-data/` (README there).
- Set P is the user's own pair picks (**human**). The ladders carry **physical, agent-made** labels.
- The 690 new high-ISO frames are being rated by another agent. Treat them as design only.

## 1. Settled in round 3 (no need to revisit unless you disagree)

- f/2 noise-line step (revised, see problem 6): not a step at f/2. The read variance rises smoothly as the aperture opens and the gain is digital. Your mixed analog-gain model is contradicted at ISO 12800 and 51200 (lossless comb test); the C-RAW sessions at 100-25600 are consistent with a digital gain.
- The ring in our ACF maps is the sigma-6 detrend. The same detrend biases lag-1 by about -0.007.
- Band Ladder over-subtracts octave-0 noise at 25600-51200. The measured factor relative to octave 1 is 0.97 and 0.88,
  not 0.83.
- The 1-D lattice detector does not work; only 2-D subband coefficients sit on the lattice.

## 2. Open problems

1. **Why does an equal-vote tile median gain on real high-ISO bursts and lose on static stacks?**
   - P at ISO >= 6400: tile median +0.048 [+0.021, +0.082] over the whole crop. Restricted to informative tiles
     (burst-median T > 0.3) the gain falls to +0.018 (CI spans 0).
   - Energy weighting removes it, and inverse-variance weighting gives +0.000.
   - On the ladders every variant except the informative-only median loses near focus.
   - Our hypothesis: in wildlife crops the high-energy tiles are often off-subject (branches, background edges,
     specular glints), while low-texture subject tiles follow focus.
   - Alternatives you see? Which estimator is consistent under "a subset of tiles follows a different blur
     process"? Examples: a two-component mixture per tile with a shared blur and a nuisance component; a rank-based
     statistic per tile (Kendall-type votes) with a known null.
   - D8 has the per-tile values. Report pair accuracy on P with the review's protocol, and say how you would avoid
     tuning on P (it is our discovery set).
2. **The noise shape at 6400-51200.**
   - With the detrend bias removed, true lag-1 is about +0.007-0.010 at 12800-25600 and about +0.033 at 51200. The
     high-band PSD falls 2-5 % (6400-25600) and 18 % (51200).
   - Fit a kernel (or a sum: a read-noise spectrum plus a shot-noise spectrum) to the D1 radial PSDs and the 2D ACF
     maps with the detrend modelled explicitly, and check the fit's moments numerically.
   - Hypothesis to test: read noise has a slightly non-white spectrum, and its share grows with ISO. The Dark Strip
     planes in D2 are pure read noise. Their high-passed lags are 0.00-0.02 horizontal and 0.01-0.03 vertical (also
     biased by the detrend): anisotropic.
3. **A per-ISO octave noise calibration for Band Ladder.**
   - Design the estimator: from the burst's own most-defocused frames, or from a library of defocused frames per body
     and ISO.
   - How do we avoid circularity when the most-defocused frames are chosen by the reading itself?
4. **C-RAW quantiser model.**
   - LibRaw is a decoder; the encoder's dead zone is unknown.
   - Our numbers: plain rounding raises the variance; the 0.66-0.69 dark-tile compression at ISO 640 needs a dead
     zone, and the step varies 5-36 DN inside one low-ISO frame.
   - If we export the per-block QP map from our decoder, how should a per-tile expected-variance correction for the
     Alias Map be built (all three wavelet levels, not only L0), and how would you fit w from data?
5. **Error budget at ISO >= 6400 we can measure.**
   - The only reproduced term is |du| < 0.5: 17 % of pairs at accuracy 0.56.
   - Clear consensus pairs reach 0.907 (n 172); split-vote pairs 0.532 (n 173, votes defined against the true
     order, which leaks the label).
   - Propose a label-free split definition, and a decomposition whose terms do not have to be forced to sum to the
     total.
6. **The f-number gain: we measured it; what is its mechanism, and what does it predict?**
   - Cap-on frames, one body, three lenses (RF 50 f/1.4L VCM, EF 50 f/1.8 STM, RF 70-200 f/2.8 at 183 mm; the 70-200 also with a 2x teleconverter), interleaved apertures, no drift. Ratio of the green read variance b to the value at f/4, ISO 12800: f/1.4 1.186, f/1.6 1.167, f/1.8 1.135, f/2 1.104, f/2.2 1.073, f/2.5 1.043, f/2.8 1.029, f/3.2 1.027, f/3.5 1.021, f/4 and slower 1.000. The same at ISO 100-12800, slightly lower at 25600 (f/1.4 1.179) and lower at 51200 (f/1.4 1.149). Uniform over the frame, instant after an aperture change. Same on both 50 mm lenses within 0.5 %, and on the 70-200 (f/2.8 1.025-1.028 vs f/4). With the 2x teleconverter the gain follows the recorded (effective) f-number.
   - Lossless comb test (histogram comb frequency of the code values): at ISO 12800 f/1.4 0.3332, f/2 0.1968, f/2.2 0.1413 cycles per code; g from the comb squared matches the b ratio within 0.4 %. At ISO 51200 the same peaks. Our inferred form: g = U / (U - d_N), d_N fixed per f-number, U = 4 at ISO 12800 and 5 at ISO 51200. The gain acts on the whole read chain, so it comes after the ADC (inferred; the ratio is flat from ISO 100 to 12800).
   - Lit frames (ISO 6400, electronic, pair method): the shot-noise slope a scales by g = sqrt(b ratio): f/2 1.044-1.049 (predicted 1.051), f/2.8 1.014 (1.014); f/1.4 1.075 (1.090, poor flat field).
   - Questions:
     - Is there a known mechanism: a digital gain applied per aperture to compensate lens transmission or sensor angular response, a vignetting-correction block, or a per-lens gain table? What would give U = 4 at ISO 12800 and 5 at ISO 51200? Please check your form against a plain gain model with rounding, in code, and say what it predicts for the comb at ISO 6400 and 25600 lossless (we have C-RAW only there).
     - Why does the effect differ by colour (R > G > B: f/1.4 1.232 / 1.188 / 1.161 at ISO 12800)? A white-balance-like per-channel gain, or a chromatic angular response?
     - Within one f-number, a rises about 2 % per doubling of signal (f/2: 17.2 at mean 600 DN, 17.7 at 1158). Cause: a nonlinear response, PRNU, or the gain?
     - Shutter mode and drive mode: full electronic has 1.66-1.68x the read variance of EFC and mechanical; EFC equals mechanical (single-shot drive). Frames in continuous low drive with EFC read 1.9x higher than single-shot EFC (inferred, one earlier set). Anything published on Canon's readout modes (global vs rolling, ADC resolution, row binning) that predicts a 1.66x variance?
   - Data: D9 (noise line vs aperture) and the new cap-on sessions; ask if you want histograms or comb spectra.

## 3. Data we can add (ask)

- Per-block QP maps (LibRaw `qpTable` per tile) for C-RAW frames at ISO 100-12800, aligned to the D3 coefficient
  grids.
- Subject-mask tile flags for the D8 tiles (which of the 16 tiles lie on the detected subject).
- Dark Strip PSDs (all four planes) for lossless and C-RAW at ISO 1000-25600, and flat-field PSDs where we have them.
- The Band Ladder octave energies of every ladder frame at both zones, with the noise terms we subtract (already in
  D7; ask if a new zone helps).

## 4. Reply

Any format. Please keep:
- sourced vs inference marks;
- a kill test per idea;
- "Could not verify";
- "Files used".

Please check each predicted number in code before you report it: two kernel predictions and one variance table in
round 3 did not match their own formulas.
