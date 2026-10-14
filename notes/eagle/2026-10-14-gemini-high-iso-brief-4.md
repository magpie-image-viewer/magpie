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

- f/2 noise-line step: an analog gain of about 1.08 ahead of 70-80 % of the read noise fits ISO 6400-25600 (a x
  1.075-1.082, b x 1.12-1.13, b/a^2 lower at f/2). At ISO 100-800 the b ratio falls to 1.04-1.08, as expected.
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
6. **What does the f/2 raw gain depend on, and how should the noise pool handle it?**
   - Our evidence is one body, one 50 mm lens, electronic shutter, one night: f/2 vs f/4 and slower gives a x about
     1.08 and b x 1.12-1.13 at ISO 6400-25600 (D9). Every f/2 frame was shot before every slower frame, so aperture and
     clock time are not separated yet. A capture to separate them is planned (alternating f/2, f/4, f/2, f/4 with the cap
     on and on a flat field; electronic first curtain as a second arm).
   - Our noise pool (Frame Noise, step 2) keys on model, ISO, shutter mode and bit depth. It has no f-number. We must
     decide between an f-number bucket (edge unknown: f/2.8 and wider vs slower?) and pooling per burst (no edge
     needed, fewer frames per pool). We must also say which parameters carry the step: a only, or a and b.
   - Questions:
     - Does the gain depend on the f-number alone, or also on the lens, the focal length, the field position (centre
       vs corner) or the aperture value the camera records? Is it applied per frame, per field position, or by the
       lens? Please give sources (Canon technical notes, measurement sites, patents on microlens or vignetting gain
       compensation) and mark forum posts as weak.
     - Is there a physical reason for the step to start at f/2.8 or at f/2, or does it grow smoothly with the
       f-number (an analog gain per stop, or a per-pixel microlens-angle correction)? What does that predict for f/1.2
       and f/1.4 lenses, and for f/4 and slower?
     - What is the smallest measurement set that settles it (lenses, apertures, ISOs, frames per cell), and what
       result would make a bucket the wrong design?
     - Does a per-frame own estimate of a already absorb it? Which of our readings would still be wrong if the pool
       is, for example, 10 % off in a: please estimate with our noise model, and check the number in code.
   - Data: D9 (noise line vs aperture; ISO 100-51200, same lens, electronic shutter and EFC at f/2). We have no
     second lens or body at f/2 yet, and we say so; do not fill the gap with a guess.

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
